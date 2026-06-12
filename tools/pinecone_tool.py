import os
from pinecone import Pinecone
from typing import List,Dict,Any
from dotenv import load_dotenv
from http import HTTPStatus
import dashscope
load_dotenv()
import logging
from pinecone import ServerlessSpec
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class PineconeVectorDB():
    """Pinecone 向量数据库封装。

    菜品推荐不是直接用 SQL LIKE 查，而是走语义检索：
    1. 从 MySQL 读取菜品信息。
    2. 用 DashScope embedding 模型把菜品文本转成向量。
    3. 把向量存到 Pinecone。
    4. 用户提问时，也转成向量，再去 Pinecone 找最相似的菜品。
    """
    def __init__(self):
        # 真实项目中 API Key 不应该写默认值到代码里，应该只从 .env 或密钥管理服务读取。
        # 这里保留原写法，但你落地时建议把默认 key 删除。
        self.pinecone_api_key = os.getenv("PINECONE_API_KEY","pcsk_mLPRu_GyEJ4aN2S1XmgpApQeorGkRHTyz4dduz99MBp8x2gybdN5M9rnqC9JyDRMSkY8Z")
        self.dashscope_api_key = os.getenv("DASHSCOPE_API_KEY","sk-a21cab5e355943ceab6a1e6fd9a16d18")
        self.pinecone_env = os.getenv("PINECONE_ENV","us-east-1")
        self.index_name ="menu-items-1"
        self.embedding_model ="text-embedding-v4"
        self.dimension =1536
        self.pc = None
        self.index = None




    def initialize_connection(self)->bool:
        """初始化向量数据库，创建索引"""
        try:
            if not self.pinecone_api_key:
                logger.error("PINECONE_API_KEY environment variable not set")
                return False

            self.pc = Pinecone(api_key=self.pinecone_api_key)

            if not self.pc.has_index(self.index_name):
                # 如果 Pinecone 里还没有这个索引，就创建一个。
                # dimension 必须和 embedding 模型输出维度一致，否则 upsert/query 会失败。
                self.pc.create_index(
                    name = self.index_name,
                    vector_type="dense",
                    dimension = self.dimension,
                    metric="cosine",
                    spec=ServerlessSpec(cloud="aws",region=self.pinecone_env)
                )

            self.index = self.pc.Index(self.index_name)

            logger.info("Index created成功")
            return True


        except Exception as e:
            logger.error(f"初始化pinecone客户端失败{e}")
            return False




    def clear_index_vectors(self)->bool:

        """删除向量数据库里面的向量数据"""

        try:
            if not self.index and not self.initialize_connection():
                logger.error("索引不存在")
                return False
            vector_status = self.index.describe_index_stats()
            count = vector_status["total_vector_count"]
            if count == 0:
                logger.info("数据为零，不需要删除")
                return True

            self.index.delete(delete_all=True)
            logger.info("成功删除索引下的所有数据")
            return True
        except Exception as e:
            logger.error(f"删除数据失败{e}")
            return False

    def _embedding_content(self,content:str)->List[float]:

        """content转向量，返回的是向量列表"""

        try:
            if not self.dashscope_api_key:
                logger.error("DASHSCOPE_API_KEY environment variable not set")
                return None

            resp =dashscope.TextEmbedding.call(
                api_key=self.dashscope_api_key,
                model=self.embedding_model,
                input=content,
                dimension=self.dimension,
            )
            if resp.status_code == HTTPStatus.OK:
                logger.info("向量化成功")
                return resp.get("output").get("embeddings")[0].get("embedding")
            else:
                logger.error("调用向量模型请求失败")
                return None

        except Exception as e:
            logger.error(f"发送模型请求失败{e}")
            return None



    def _validate_datasourse(self,validation_content:str)->bool:
        """
        判断数据源存不存在
        判断数据源的数据是不是有效的
        """
        if not validation_content:
            logger.error("数据源不存在")
            return False
        validate_result_str = ("查询数据库结果失败","当前无可用的菜品")
        return not validation_content.startswith(validate_result_str)


    def _split_content(self,split_content:str)->List[str]:
        """把菜单长文本切成多个小块。

        向量检索通常不会把一整本菜单塞成一个向量；
        切成较小 chunk 后，用户问“素菜”“川菜”时更容易命中具体菜品。
        """
        try:
            from langchain_text_splitters import RecursiveCharacterTextSplitter

            text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=100,
                chunk_overlap=0,
                separators=["\n"],
                length_function=len
            )
            docs = text_splitter.create_documents([split_content])

            clean_docs = []
            for doc in docs:
                page_content = doc.page_content
                clear_content = page_content.strip()
                clean_docs.append(clear_content)

            return clean_docs

        except Exception as e:
            logger.error(f"<菜品信息切割失败>{e}")
            return []

    def upsert_menu_data(self,menu_data:str,batch_size:int,clear_existing:bool=True)->bool:
        """
        将文本数据menu转化成向量存储到向量数据库里面
        每batch_size存储一次
        要不要进行clear_existing删除操作
        """
        try:
            if not menu_data:
                if clear_existing:
                    self.clear_index_vectors()
                    logger.info("数据去除完成")
                from smart_diancan.tools.db_tool import get_all_meau_items
                menu_items_str = get_all_meau_items()

                if not self._validate_datasourse(menu_items_str):
                    logger.error("<数据源不存在，或者不符合>")
                    return False

                embdding_chunks =self._split_content(menu_items_str)
                if  not embdding_chunks:
                    logger.error("<<切片失败不能进行向量化>>")
                    return False

                batch=[]
                for line_number, chunk in enumerate(embdding_chunks,start=1):
                    # 每个菜品文本块都要先转成 embedding 向量。
                    vector_content  = self._embedding_content(chunk)

                    if not vector_content or len(vector_content)!=self.dimension:
                        logger.error("<<向量不存在，或者维度不匹配>>")
                        return False
                    if not self.index and not self.initialize_connection():
                        logger.error("<索引不存在>")
                        return False


                    menu_medata ={
                        # metadata 是向量之外的附加信息。
                        # 查询命中后，我们靠 content 给大模型补上下文，靠 dish_id/line_number 追溯来源。
                        "content":chunk,
                        "line_number":line_number,
                        "dish_id":f"菜品id:{line_number}",
                        "type":"menu_item"
                    }

                    unique_vector_id =str(line_number)
                    batch.append((unique_vector_id,vector_content,menu_medata))

                    if len(batch)>=batch_size:
                        # 批量写入比一条条写入更高效。
                        self.index.upsert(vectors=batch)
                        batch=[]

                if batch:
                    self.index.upsert(vectors=batch)
                logger.info("<切分数据成功存储>")
                return True
            else:
                logger.info("处理文本数据")
                logger.info("向量化文本数据")
                logger.info("向量化文本数据，存储到向量数据库里面")
                return False

        except Exception as e:
            logger.error(f"同步文本数据到向量数据库失败{e}")
            return False

    def search_similar_menu_items(self,query:str,top_k:int=2)->List[Dict[str,Any]]:
        """用用户问题检索最相似的菜品文本。"""
        try:
            if not self.index and not self.initialize_connection():
                logger.error("索引不存在")
                return []

            query_vector = self._embedding_content(query)
            if not query_vector or len(query_vector) != self.dimension:
                logger.error("<<向量不存在，或者维度不匹配>>")
                return []

            similae_result = self.index.query(
                vector=query_vector,
                top_k=top_k,
                include_metadata=True
            )
            matches_result = similae_result["matches"]
            if not matches_result:
                logger.error("未找到相似性文档")
                return []

            final_matches_result=[]
            for item in matches_result:
                match_item = {
                    "id":item["id"],
                    "score":item["score"],
                    "content":item["metadata"]["content"],
                    "line_number":item["metadata"]["line_number"],
                }
                final_matches_result.append(match_item)
            logger.info("查询文档内容成功")
            return final_matches_result


        except Exception as e:
            logger.error(f"检索信息失败{e}")
            return []


pinecone_db =PineconeVectorDB()

def pinecone_input(menu_data:str=None,clear_existing:bool=True)->bool:
    """外部调用的同步入口：把菜单数据写入 Pinecone。"""
    return pinecone_db.upsert_menu_data(menu_data=menu_data,batch_size=10,clear_existing=clear_existing)

def search_menu_item(query:str,top_k:int=2)->List[Dict[str,Any]]:
    """外部调用的检索入口：返回相似菜品列表。"""
    result = pinecone_db.search_similar_menu_items(query,top_k)

    if not result:
        logger.error("没有查询到信息")
        return []

    return result

def  search_menu_with_id(query:str,top_k:int=2)->Dict[str,Any]:
    """检索相似菜品，并额外抽取菜品 ID。

    mcp.menu_inquery 会把 content 交给大模型生成推荐理由，
    同时把 ids 返回给 API，方便前端后续展示或下单。
    """
    match_result = search_menu_item(query,top_k)
    if not match_result:
        return {}
    ids=[]
    for item in match_result:
        content=item["content"]
        import re
        re_match = re.match(r"菜品ID:\s*(\d+)",content)
        id = re_match.group(1) if re_match else item["id"]
        ids.append(id)

    return {
        "content":[item["content"] for item in match_result],
        "ids":ids,
        "score":[item["score"] for item in match_result],
    }






if __name__ == '__main__':
    # print("测试pinepone的客户端连接测试")
    # pinecone_db.initialize_connection()
    # print("插入数据库菜品信息")
    # pinecone_db.upsert_menu_data(menu_data=None,batch_size=10)
    # print("相似性菜品信息检索")
    # silimar=pinecone_db.search_similar_menu_items(query="川菜有关的菜系",top_k=2)
    # print(silimar)
    # for item in silimar:
    #     print(item)
    print("使用全局来查询数据")
    similar = search_menu_item(query="推荐一下素菜系列")
    print(similar)

