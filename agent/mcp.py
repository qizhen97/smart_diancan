import logging
import os
from typing import Dict, Any
from smart_diancan.tools.pinecone_tool import search_menu_with_id
from smart_diancan.tools.llm_tool import llm_call
from smart_diancan.tools.amap_tool import check_delivery_range,PathInputModel
from langchain_core.tools import tool, ToolException


def load_prompt_template(prompt_file_name :str)->str:
    """读取 prompt 目录下的提示词模板。

    工程里把提示词放到 txt 文件，而不是直接写死在代码里，有两个好处：
    1. 业务同学或你自己调提示词时，不需要改 Python 逻辑。
    2. 不同工具可以维护不同 prompt，职责更清楚。
    """
    try:
        #定位到路径
        current_file_path = os.path.abspath(__file__)
        current_file_dir = os.path.dirname(current_file_path)
        project_dir = os.path.dirname(current_file_dir)
        #拼接提示词完整目录
        prompt_file_path = os.path.join(project_dir,"prompt",f"{prompt_file_name}.txt")
        #读文件
        with open(prompt_file_path,"r",encoding="utf-8") as f:
            return f.read().strip()
    except Exception as e:
        logging.error(f"{prompt_file_name}<UNK>{e}")


@tool
def general_inquiry(query:str,context:str)->str:
    """
    常规问询工具，
    处理用户的一般性问题：餐品介绍服务信息
    营业时间联系方式
    优惠活动会员服务
    其他有关菜品的咨询
    :param query:
    :param context:
    :return:
    """
    try:
        #加载提示词
        prompt_template = load_prompt_template("general_inquery")
        #调用llm
        # 当前项目还没有真正接入用户历史记录，所以 context 先置空。
        # 如果以后接入数据库/Redis 存聊天记录，可以把历史对话拼到这里。
        context = ""
        full_query = f"用户的历史记录信息为{context}\n\n,用户的询问的问题是{query}\n\n请你结合历史记录和用户的问题来回答问题"  if  context else f"无用户的历史记录信息，用户的询问的问题是{query}\n\n请你结合历史记录和用户的问题来回答问题"
        llm_response = llm_call(full_query,prompt_template)
        #写回用户的记录信息（tool)

        return llm_response
    except Exception as e:
        raise ToolException(f"工具查询失败{e}")



@tool
def menu_inquery(query:str) ->Dict[str,Any,]:
    """菜品咨询工具。

    这就是一个典型 RAG 流程：
    1. 用用户问题去向量数据库检索相似菜品。
    2. 把检索到的菜品文本作为上下文。
    3. 再让大模型基于上下文回答，而不是凭空编。
    """
    try:
        #加载菜品推荐的提示词
        prompt_template = load_prompt_template("menu_inquiry")

        #寻早上下文（向量数据库）
        similar_result = search_menu_with_id(query)
        if similar_result and similar_result.get('content'):
            menu_contents_context ="\n".join([f" -{item}" for item in similar_result['content']])
            full_query = f"用户的提问是{query}\n\n检索到的菜品信息是{menu_contents_context}\n\n请你基于上面信回答用户问题"
        else:
            full_query = f"暂无菜品信息\n\n用户的问题是{query}\n\n请你基于基本的菜品信息回答用户的问题"
        #调用大模型回答问题

        llm_response = llm_call(full_query,prompt_template)
        return {
            "recommendation":llm_response,
            # api/main.py 里读取的是 menu_ids，所以这里保持字段名一致。
            "menu_ids":similar_result.get('ids',[])
        }
    except Exception as e:
        raise ToolException(f"{e}")


@tool
def delivery_check_tool(address:str ,travel_model:PathInputModel)->str:
    """
    配送范围检查工具，检查配送地址是不是再配送范围内，并且提供距离信息
    :param address:配送的地址信息
    :param travel_model:配送方式
    :return:
    """
    try:
        # 这里直接复用 tools/amap_tool.py 中封装好的配送范围检查逻辑。
        # mcp.py 这一层只负责把工具结果整理成适合用户阅读的文本。
        check_delivery_range_result = check_delivery_range(address,travel_model)

        if check_delivery_range_result['status']=="success":
            status_text = "可以配送" if check_delivery_range_result['in_range'] else "不可以配送"
            response = f"""
                    配送信息查询结果：
                    配送地址：{check_delivery_range_result['formatted_address']}
                    配送距离：{check_delivery_range_result['distance']}公公里（骑电瓶车）
                    配送状态：{status_text}
                    """.strip()

        else:
            response = f"配送查询失败{check_delivery_range_result['message']}"

        return response
    except Exception as e:
        raise ToolException(f"{e}")


if __name__ == '__main__':
    check_delivery_range_result = delivery_check_tool.invoke({"address":"北京大学海淀区","travel_model":'3'})
    print(check_delivery_range_result)




