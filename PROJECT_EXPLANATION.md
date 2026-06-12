# 智能点餐小助手项目详解

这份文档用来帮助你真正理解 `smart_diancan` 项目：它解决什么问题、请求是怎么流动的、每个文件负责什么、代码为什么这样写，以及如果你自己从零敲一遍，应该按什么顺序实现。

## 1. 项目整体是什么

这个项目是一个基于 FastAPI + 大模型 + 工具调用 + 向量检索 + 高德地图的智能点餐后端。

它主要提供三类能力：

1. 常规餐厅咨询  
   例如：营业时间、地址、电话、优惠活动。

2. 智能菜品推荐  
   例如：推荐川菜、有什么素菜、有没有不辣的菜。  
   这里会用到向量数据库 Pinecone，把用户问题和菜品信息做语义匹配。

3. 配送范围检查  
   例如：能不能送到某个地址。  
   这里会调用高德地图 API，把地址转成经纬度，再计算距离。

整个项目可以理解成一个简化版 AI Agent 系统：

```text
用户问题
  -> FastAPI 接口
  -> service 业务层
  -> assistant 意图识别
  -> 选择工具
  -> 调用数据库 / 大模型 / 向量库 / 高德地图
  -> 返回结果
```

## 2. 项目目录结构

```text
smart_diancan/
  run.py
  requirements.txt
  .env

  api/
    main.py

  service/
    diancan_service.py

  agent/
    assistant.py
    mcp.py

  tools/
    llm_tool.py
    db_tool.py
    pinecone_tool.py
    amap_tool.py

  prompt/
    general_inquery.txt
    menu_inquiry.txt
```

每一层的职责如下：

```text
run.py
  负责启动服务

api/
  负责接收 HTTP 请求，返回 HTTP 响应

service/
  负责承接 API 层请求，把请求转给对应业务能力

agent/
  负责 AI Agent 的核心逻辑：判断用户意图、选择工具、执行工具

tools/
  负责真正干活：调用大模型、查数据库、查向量库、查高德地图

prompt/
  存放大模型提示词
```

## 3. 推荐阅读代码顺序

不要一上来从 `tools/` 开始看。工具层细节比较多，会让你迷路。

建议按下面顺序读：

1. `run.py`  
   先看项目怎么启动。

2. `api/main.py`  
   看项目暴露了哪些接口，请求和响应长什么样。

3. `service/diancan_service.py`  
   看 API 请求如何进入业务层。

4. `agent/assistant.py`  
   看最核心的 Agent 流程：意图识别、重试、兜底、工具调用。

5. `agent/mcp.py`  
   看三个工具分别怎么处理常规咨询、菜品推荐、配送查询。

6. `tools/llm_tool.py`  
   看项目如何统一调用大模型。

7. `tools/db_tool.py`  
   看项目如何连接 MySQL 并读取菜单。

8. `tools/pinecone_tool.py`  
   看项目如何把菜单做成向量，并根据用户问题检索相似菜品。

9. `tools/amap_tool.py`  
   看项目如何调用高德地图做地址解析和配送距离判断。

这个阅读顺序就是项目的真实执行顺序，按这个顺序看最容易理解。

## 4. 启动入口：run.py

`run.py` 是项目的启动文件。

核心代码逻辑是：

```python
from api.main import app

uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")
```

含义是：

1. 从 `api/main.py` 导入 FastAPI 应用对象 `app`。
2. 使用 `uvicorn` 启动 Web 服务。
3. 服务地址是 `http://127.0.0.1:8000`。

你可以把 `run.py` 理解成项目的开关。

## 5. 接口层：api/main.py

`api/main.py` 是 Web 接口层。

它主要做三件事：

1. 创建 FastAPI 应用。
2. 定义请求体和响应体模型。
3. 定义接口函数，把请求交给 service 层。

### 5.1 FastAPI app

```python
app = FastAPI(title="智能点餐小助手", description="智能点餐小助手,主要提供三个接口")
```

这个 `app` 对象就是整个 HTTP 服务。

`run.py` 里启动的就是它。

### 5.2 健康检查接口

```python
@app.get("/healthy")
def healthy():
    return {"status":"ok"}
```

这个接口用来判断服务是否正常运行。

请求：

```text
GET /healthy
```

返回：

```json
{
  "status": "ok"
}
```

### 5.3 菜单列表接口

```python
@app.get("/menu/list", response_model=MenuListResponse)
async def menu_list_endpoint():
    from smart_diancan.service.diancan_service import get_menu
    menu = get_menu()
```

这个接口负责返回所有可用菜品。

调用链路是：

```text
/menu/list
  -> service.diancan_service.get_menu()
  -> tools.db_tool.get_menu_item()
  -> MySQL menu_items 表
```

也就是说，接口本身不写 SQL。它只负责接收请求和返回结果，真正查数据库是在 `tools/db_tool.py`。

### 5.4 智能对话接口

```python
@app.get("/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest):
    from smart_diancan.service.diancan_service import smart_chat
    result = smart_chat(request.query)
```

这个接口是项目最核心的入口。

用户输入一个问题，比如：

```text
推荐几个不辣的菜
```

它不会直接回答，而是把问题交给 Agent：

```text
/chat
  -> service.smart_chat()
  -> agent.assistant.chat_with_assistant()
  -> SmartRestaurantAssistant.invoke()
```

Agent 会先判断这个问题属于哪一类：

```text
常规问题？
菜单问题？
配送问题？
```

然后再选择具体工具处理。

### 5.5 配送范围接口

```python
@app.post("/delivery", response_model=DeliveryResponse)
async def delivery_endpoint(delivery: DeliveryRequest):
    check_delivery_range_response = check_delivery_range(
        delivery.address,
        delivery.travel_model
    )
```

这个接口用于判断某个地址是否可以配送。

请求体大概是：

```json
{
  "address": "武汉大学",
  "travel_model": "2"
}
```

`travel_model` 的含义：

```text
1 -> walking      步行
2 -> electrobike  电动车
3 -> driving      驾车
```

调用链路：

```text
/delivery
  -> service.check_delivery_range()
  -> tools.amap_tool.check_delivery_range()
  -> 高德地图地址解析
  -> 高德地图路径规划
  -> 判断是否超过配送半径
```

## 6. 业务层：service/diancan_service.py

service 层很薄。

它主要负责“转发请求”，而不是写复杂逻辑。

```python
def get_menu():
    from smart_diancan.tools.db_tool import get_menu_item
    menu = get_menu_item()
    return menu
```

这个函数把菜单查询交给 `tools/db_tool.py`。

```python
def smart_chat(user_query: str):
    from smart_diancan.agent.assistant import chat_with_assistant
    return chat_with_assistant(user_query)
```

这个函数把智能对话交给 `agent/assistant.py`。

为什么要有 service 层？

因为它可以隔离 API 和底层工具。以后你想换数据库、加缓存、加权限校验、记录用户日志，都可以放在 service 层，而不是把 API 函数写得很乱。

## 7. Agent 核心：agent/assistant.py

这个文件是整个项目最重要的部分。

它定义了：

```python
class SmartRestaurantAssistant:
```

这个类就是智能点餐 Agent。

### 7.1 工具注册表

```python
self.tool = {
    "general_inquiry": general_inquiry,
    "menu_inquiry": menu_inquery,
    "delivery_check_tool": delivery_check_tool,
}
```

这就是工具注册表。

大模型后面会返回一个 `tool_name`，比如：

```json
{
  "tool_name": "menu_inquiry",
  "format_query": "推荐不辣的素菜"
}
```

程序拿到 `tool_name` 之后，就去 `self.tool` 里找到真正的工具函数。

### 7.2 意图识别 prompt

`assistant.py` 中有一大段 `self.instruction`。

它的作用是告诉大模型：

```text
你不是直接回答用户问题。
你要判断用户问题应该交给哪个工具处理。
你必须返回 JSON。
```

返回格式必须是：

```json
{
  "tool_name": "工具名称",
  "format_query": "处理后的用户问题"
}
```

这一步非常重要。

因为程序不能稳定理解一段自然语言解释，但可以稳定解析 JSON。

### 7.3 清洗大模型返回值

```python
def clean_llm_response(self, response: str):
```

为什么需要这个函数？

因为大模型有时会返回：

```text
```json
{"tool_name": "menu_inquiry", "format_query": "推荐川菜"}
```
```

或者在 JSON 前后加一些解释。

但程序后面要执行：

```python
json.loads(clean_response)
```

`json.loads()` 只能解析纯 JSON。

所以这个函数会把 JSON 外面的无关内容去掉，只保留 `{...}`。

### 7.4 意图识别

```python
def _analyze_intention(self, user_query: str, log_err: Optional[str] = None):
```

这个函数做一次大模型意图识别。

流程是：

```text
用户问题
  -> llm_call()
  -> 清洗返回内容
  -> json.loads()
  -> 校验 tool_name 和 format_query
  -> 返回结构化结果
```

它会校验两件事：

1. 返回结果必须包含 `tool_name` 和 `format_query`。
2. `tool_name` 必须存在于工具注册表中。

这样可以防止大模型返回一个不存在的工具名。

### 7.5 重试机制

```python
def analyse_intention_with_retry(self, user_query: str):
```

大模型不一定每次都返回合法 JSON。

所以这里用了重试机制：

```text
第 1 次调用大模型
  -> 如果 JSON 正确，直接返回
  -> 如果失败，记录错误

第 2 次调用大模型
  -> 把上次错误原因放回 prompt
  -> 让大模型重新输出

第 3 次调用大模型
  -> 仍然失败，就进入兜底逻辑
```

这就是工程落地里很重要的一点：

AI 会不稳定，所以一定要有重试和兜底。

### 7.6 兜底逻辑

```python
def _analyse_intention_fallback(self, user_query: str):
```

如果大模型连续失败，就用关键词判断：

```python
delivery_keywords = ["配送", "送到", "送达", "送货", "外卖", "地址", "区域", "范围"]
menu_keywords = ["菜单", "菜品", "推荐", "点单", "招牌", "特色", "什么好吃", "有什么菜"]
```

如果用户问题里包含配送相关关键词，就走配送工具。

如果包含菜单相关关键词，就走菜单工具。

否则默认走常规咨询工具。

这一步保证了：即使大模型格式失控，系统也不至于完全崩掉。

### 7.7 执行工具

```python
def execute_tool(self, tool_name: str, tool_param: str):
```

这个函数负责真正调用工具。

不同工具需要不同参数：

```python
if tool_name == "general_inquiry":
    tool_result = tool_obj.invoke({"query": tool_param, "context": ""})
elif tool_name == "menu_inquiry":
    tool_result = tool_obj.invoke({"query": tool_param})
else:
    tool_result = tool_obj.invoke({"address": tool_param, "travel_model": "2"})
```

这里的 `.invoke()` 是 LangChain tool 的调用方式。

### 7.8 Agent 主流程

```python
def invoke(self, user_query: str):
    structured_too = self.analyse_intention_with_retry(user_query)
    tool_name = structured_too["tool_name"]
    too_param = structured_too["format_query"]
    tool_result = self.execute_tool(tool_name, too_param)
    return tool_result
```

这是你最应该背下来的主流程：

```text
1. 分析用户意图
2. 得到工具名和工具参数
3. 调用工具
4. 返回工具结果
```

## 8. 工具集合：agent/mcp.py

这个文件里定义了三个 LangChain 工具。

### 8.1 prompt 加载函数

```python
def load_prompt_template(prompt_file_name: str) -> str:
```

它负责从 `prompt/` 目录读取提示词文件。

为什么 prompt 要单独放文件？

因为提示词经常需要调。如果写死在代码里，每次改 prompt 都要动 Python 逻辑，维护起来不舒服。

### 8.2 常规咨询工具

```python
@tool
def general_inquiry(query: str, context: str) -> str:
```

这个工具处理：

```text
营业时间
餐厅地址
联系方式
优惠活动
投诉建议
预约咨询
```

它会读取：

```text
prompt/general_inquery.txt
```

这个 prompt 里面写了餐厅的固定信息，比如营业时间、地址、电话、优惠活动。

然后调用：

```python
llm_call(full_query, prompt_template)
```

让大模型基于这些固定信息回复用户。

### 8.3 菜品咨询工具

```python
@tool
def menu_inquery(query: str) -> Dict[str, Any]:
```

这个工具是 RAG 流程。

RAG 全称是 Retrieval-Augmented Generation，中文可以理解成“检索增强生成”。

它的流程是：

```text
用户问题
  -> 去向量数据库检索相关菜品
  -> 拿到菜品文本
  -> 把菜品文本和用户问题一起交给大模型
  -> 大模型基于真实菜品信息生成回答
```

代码中对应：

```python
similar_result = search_menu_with_id(query)
```

这一步从 Pinecone 检索相似菜品。

然后：

```python
menu_contents_context = "\n".join([f" -{item}" for item in similar_result["content"]])
full_query = f"用户的提问是{query}\n\n检索到的菜品信息是{menu_contents_context}\n\n请你基于上面信回答用户问题"
```

这一步把检索到的菜品拼成上下文。

最后：

```python
llm_response = llm_call(full_query, prompt_template)
```

让大模型基于真实菜品回答。

返回结果：

```python
{
    "recommendation": llm_response,
    "menu_ids": similar_result.get("ids", [])
}
```

`recommendation` 是推荐文案，`menu_ids` 是命中的菜品 ID。

### 8.4 配送检查工具

```python
@tool
def delivery_check_tool(address: str, travel_model: PathInputModel) -> str:
```

这个工具调用 `tools/amap_tool.py` 中的配送检查函数。

流程是：

```text
用户地址
  -> 高德地理编码
  -> 得到经纬度
  -> 高德路径规划
  -> 得到距离和时间
  -> 判断是否在配送范围
  -> 组织成用户能看懂的文本
```

## 9. 大模型工具：tools/llm_tool.py

这个文件封装了统一的大模型调用函数：

```python
def llm_call(query: str, system_instruction: str):
```

它会从 `.env` 读取：

```text
DASHSCOPE_API_KEY
DASHSCOPE_API_BASE
DASHSCOPE_MODEL_NAME
```

然后用 LangChain 的 `ChatOpenAI` 创建模型对象。

虽然类名叫 `ChatOpenAI`，但只要服务兼容 OpenAI API 协议，也可以接通 DashScope 这类模型服务。

核心代码：

```python
chat_prompt = ChatPromptTemplate.from_messages(
    [
        ("system", "{system_instruction}"),
        ("human", "{query}"),
    ]
)

chain = chat_prompt | llm
response = chain.invoke({
    "query": query,
    "system_instruction": system_instruction
})
```

这里的意思是：

```text
system_instruction 决定模型角色和规则
query 是用户问题或业务问题
prompt 和 llm 组成一条链
invoke 执行这条链
```

为什么要单独封装 `llm_call()`？

因为项目中很多地方都会调用大模型。如果不封装，每个文件都要写一遍 API Key、模型名、prompt 组装，代码会非常乱。

## 10. 数据库工具：tools/db_tool.py

这个文件负责连接 MySQL，并查询菜单数据。

### 10.1 DataBaseConnection

```python
class DataBaseConnection:
```

这个类封装了数据库连接。

它从环境变量读取：

```text
MYSQL_HOST
MYSQL_PORT
MYSQL_USER_NAME
MYSQL_USER_PASSWORD
MYSQL_DB_NAME
```

然后建立连接：

```python
self.connection = mysql.connector.connect(...)
self.cursor = self.connection.cursor(dictionary=True)
```

`dictionary=True` 表示查询结果是字典格式：

```python
{
    "id": 1,
    "dish_name": "宫保鸡丁",
    "price": 38.0
}
```

这样后面可以写：

```python
item["dish_name"]
```

而不是通过下标取值。

### 10.2 with 上下文管理

这个类实现了：

```python
def __enter__(self):
def __exit__(self, exc_type, exc_val, exc_tb):
```

所以可以这样使用：

```python
with DataBaseConnection() as db:
    db.cursor.execute(query_sql)
    menu_items = db.cursor.fetchall()
```

好处是：

```text
进入 with 时自动连接数据库
离开 with 时自动关闭数据库
```

这能避免忘记关闭数据库连接。

### 10.3 get_menu_item

```python
def get_menu_item() -> List[Dict[str, Any]]:
```

这个函数给 `/menu/list` 接口使用。

它从 `menu_items` 表查询可用菜品：

```sql
SELECT id,
       dish_name,
       price,
       description,
       category,
       spice_level,
       flavor,
       main_ingredients,
       cooking_method,
       is_vegetarian,
       allergens,
       is_available
FROM menu_items
WHERE is_available = 1
ORDER BY category, dish_name
```

然后把数据库原始字段加工成接口更容易使用的格式：

```python
processed_item = {
    "id": item["id"],
    "dish_name": item["dish_name"],
    "price": float(item["price"]),
    "formatted_price": f"¥{item['price']:.2f}",
    "description": item["description"] or "暂无描述",
    "spice_text": spice_text,
    "vegetarian_text": "是" if item["is_vegetarian"] else "否",
}
```

也就是说，数据库里可能是 `spice_level = 2`，但接口返回时会额外给一个中文文本：

```text
中辣
```

这对前端展示很友好。

### 10.4 get_all_meau_items

```python
def get_all_meau_items() -> str:
```

这个函数不是给前端接口用的，而是给向量库使用的。

它会把菜单数据拼成一段长文本：

```text
菜品ID: 1 | 菜品名称: 宫保鸡丁 | 价格: 38.00 | 菜品描述: ...
菜品ID: 2 | 菜品名称: 麻婆豆腐 | 价格: 26.00 | 菜品描述: ...
```

为什么要拼成文本？

因为 embedding 模型吃的是文本。后面 Pinecone 会把这些文本转成向量。

## 11. 向量数据库工具：tools/pinecone_tool.py

这个文件负责菜品推荐中的语义检索。

### 11.1 为什么需要向量数据库

如果用户问：

```text
有没有适合减脂吃的菜？
```

数据库里不一定有 “减脂” 这个字段。

传统 SQL 很难理解“减脂”和“低油、素菜、清淡、高蛋白”之间的语义关系。

向量检索可以解决这个问题：

```text
用户问题 -> 向量
菜品描述 -> 向量
比较两个向量的相似度
找出语义最接近的菜品
```

### 11.2 PineconeVectorDB

```python
class PineconeVectorDB:
```

这个类封装了 Pinecone 操作。

它负责：

```text
初始化 Pinecone
创建索引
清空索引
调用 embedding 模型
切分菜单文本
写入向量
检索相似菜品
```

### 11.3 初始化索引

```python
def initialize_connection(self) -> bool:
```

这个函数会：

1. 创建 Pinecone 客户端。
2. 检查索引是否存在。
3. 如果不存在，就创建索引。

创建索引时有几个关键参数：

```python
dimension = 1536
metric = "cosine"
```

`dimension` 必须和 embedding 模型输出的向量维度一致。

`metric = "cosine"` 表示使用余弦相似度比较向量相似程度。

### 11.4 文本转向量

```python
def _embedding_content(self, content: str) -> List[float]:
```

这个函数调用 DashScope 的 embedding 模型：

```python
dashscope.TextEmbedding.call(
    model=self.embedding_model,
    input=content,
    dimension=self.dimension,
)
```

输入是一段文本，输出是一个浮点数列表：

```python
[0.012, -0.034, 0.087, ...]
```

这个列表就是文本的语义向量。

### 11.5 菜单切片

```python
def _split_content(self, split_content: str) -> List[str]:
```

菜单通常是一大段文本。

如果把整段菜单做成一个向量，检索时就很难命中具体菜品。

所以这里用 `RecursiveCharacterTextSplitter` 把文本切成小块。

每个小块再单独做 embedding。

### 11.6 写入向量库

```python
def upsert_menu_data(self, menu_data: str, batch_size: int, clear_existing: bool = True) -> bool:
```

这个函数的流程是：

```text
如果需要，先清空旧向量
从 MySQL 查询菜单文本
校验菜单文本是否有效
切分菜单文本
每个文本块调用 embedding 模型
组装 metadata
批量 upsert 到 Pinecone
```

metadata 里保存了原始文本：

```python
menu_medata = {
    "content": chunk,
    "line_number": line_number,
    "dish_id": f"菜品id:{line_number}",
    "type": "menu_item"
}
```

这样检索命中后，不只是拿到向量 ID，还能拿到菜品文本。

### 11.7 检索相似菜品

```python
def search_similar_menu_items(self, query: str, top_k: int = 2):
```

流程是：

```text
用户问题
  -> embedding
  -> Pinecone query
  -> 返回 top_k 个最相似菜品
```

返回结果大概是：

```python
[
    {
        "id": "1",
        "score": 0.82,
        "content": "菜品ID: 1 | 菜品名称: ...",
        "line_number": 1
    }
]
```

`score` 越高，说明越相似。

### 11.8 search_menu_with_id

```python
def search_menu_with_id(query: str, top_k: int = 2) -> Dict[str, Any]:
```

这个函数会把检索结果整理成：

```python
{
    "content": [...],
    "ids": [...],
    "score": [...]
}
```

`mcp.py` 中的菜品推荐工具会使用这个结果。

## 12. 高德地图工具：tools/amap_tool.py

这个文件负责配送范围检查。

### 12.1 配送模式

```python
PathInputModel = Literal["1", "2", "3"]
PathMode = Literal["walking", "electrobike", "driving"]
```

项目对外暴露的是 `"1"`、`"2"`、`"3"`。

内部调用高德地图时需要转换成：

```text
1 -> walking
2 -> electrobike
3 -> driving
```

这个转换由 `PathModelConvert` 完成。

### 12.2 AmapConfig

```python
@dataclass
class AmapConfig:
```

这里保存高德地图相关配置：

```text
AMAP_API_KEY
MERCHANT_LONGITUDE
MERCHANT_LATITUDE
DELIVERY_RADIUS
DEFAULT_PATH_MODE
```

其中：

```text
MERCHANT_LONGITUDE / MERCHANT_LATITUDE 是商家坐标
DELIVERY_RADIUS 是配送半径
DEFAULT_PATH_MODE 是默认配送方式
```

### 12.3 safe_request

```python
def safe_request(base_url: str, params: dict) -> Optional[Dict]:
```

这个函数统一发送 HTTP 请求。

它做了这些事：

```text
创建带重试的 session
发送 GET 请求
遇到 HTTP 错误时抛异常
把响应转成 JSON
如果 HTTPS SSL 失败，尝试 HTTP
```

这样其他函数就不用重复写请求异常处理。

### 12.4 地址解析

```python
def geocode_address(address: str) -> Dict[str, Any]:
```

它调用高德地理编码接口：

```text
https://restapi.amap.com/v3/geocode/geo
```

作用是把中文地址转成经纬度：

```text
北京市中关村1号 -> 116.xxx,39.xxx
```

配送距离计算不能直接用中文地址，必须先转成经纬度。

### 12.5 路径规划

```python
def calculate_distance(origin_location: str, destination_location: str, path_model_input: PathInputModel):
```

它根据交通方式选择不同高德接口：

```python
path_endpoint = {
    "walking": "https://restapi.amap.com/v5/direction/walking",
    "driving": "https://restapi.amap.com/v5/direction/driving",
    "electrobike": "https://restapi.amap.com/v5/direction/electrobike",
}
```

返回距离和时间。

### 12.6 配送范围判断

```python
def check_delivery_range(address: str, path_model_input: PathInputModel = None):
```

这是配送功能的主流程：

```text
用户输入地址
  -> geocode_address 获取目的地经纬度
  -> 拼出商家经纬度
  -> calculate_distance 计算距离
  -> distance / 1000 转成公里
  -> distance <= DELIVERY_RADIUS 判断是否可配送
  -> 返回结果
```

返回结果大概是：

```python
{
    "status": "success",
    "in_range": True,
    "distance": 3.2,
    "duration": "900",
    "formatted_address": "北京市...",
    "message": "配送地址：...\n配送距离：3.20公里\n配送状态：在配送范围内"
}
```

## 13. prompt 文件

项目里有两个 prompt 文件。

### 13.1 prompt/general_inquery.txt

这个文件用于常规客服问答。

里面包含：

```text
营业时间
餐厅地址
联系方式
餐厅特点
优惠活动
投诉处理方式
```

当用户问：

```text
你们几点营业？
```

系统会用这个 prompt 约束大模型，让它基于餐厅固定信息回答。

### 13.2 prompt/menu_inquiry.txt

这个文件用于菜品推荐。

它告诉大模型：

```text
你是专业菜品咨询顾问
要基于检索到的菜品信息回答
不要凭空推荐不存在的菜
要说明推荐理由、口味、特色、搭配建议
```

这个 prompt 和 Pinecone 检索结果一起使用。

## 14. 三条核心业务流程

### 14.1 常规咨询流程

用户问：

```text
你们几点营业？
```

执行流程：

```text
/chat
  -> smart_chat()
  -> SmartRestaurantAssistant.invoke()
  -> 大模型判断 tool_name = general_inquiry
  -> general_inquiry.invoke()
  -> 读取 general_inquery.txt
  -> llm_call()
  -> 返回营业时间
```

### 14.2 菜品推荐流程

用户问：

```text
推荐几个不辣的素菜
```

执行流程：

```text
/chat
  -> smart_chat()
  -> SmartRestaurantAssistant.invoke()
  -> 大模型判断 tool_name = menu_inquiry
  -> menu_inquery.invoke()
  -> search_menu_with_id()
  -> Pinecone 语义检索
  -> 得到相关菜品文本
  -> llm_call()
  -> 返回推荐理由和菜品 ID
```

### 14.3 配送查询流程

用户问：

```text
能送到武汉大学吗？
```

执行流程：

```text
/chat
  -> smart_chat()
  -> SmartRestaurantAssistant.invoke()
  -> 大模型判断 tool_name = delivery_check_tool
  -> delivery_check_tool.invoke()
  -> geocode_address()
  -> calculate_distance()
  -> check_delivery_range()
  -> 返回是否可配送
```

也可以直接请求：

```text
POST /delivery
```

绕过 Agent，直接做配送检查。

## 15. 自己从零敲一遍的顺序

如果你想真正掌握这个项目，不要从外部服务开始敲。

建议这样复现：

### 第一步：搭 FastAPI 骨架

先实现：

```text
run.py
api/main.py
```

让 `/healthy` 能返回：

```json
{"status": "ok"}
```

### 第二步：写 service 层

实现：

```text
service/diancan_service.py
```

先写空函数或假数据。

### 第三步：写 assistant 主流程

实现：

```text
agent/assistant.py
```

先不用真的调用大模型，可以先写死：

```python
return {"tool_name": "general_inquiry", "format_query": user_query}
```

把工具调用流程跑通。

### 第四步：接入 llm_tool

实现：

```text
tools/llm_tool.py
```

让大模型能够根据 prompt 返回内容。

再把意图识别改成真实 LLM 调用。

### 第五步：写普通客服工具

实现：

```text
agent/mcp.py
prompt/general_inquery.txt
```

先完成常规问答。

### 第六步：接 MySQL 菜单

实现：

```text
tools/db_tool.py
```

让 `/menu/list` 能返回真实菜品。

### 第七步：接 Pinecone RAG

实现：

```text
tools/pinecone_tool.py
prompt/menu_inquiry.txt
```

先把菜单同步进向量库，再实现菜品推荐。

### 第八步：接高德地图

实现：

```text
tools/amap_tool.py
```

最后完成配送范围检查。

## 16. 这个项目的工程思想

这个项目虽然不大，但它包含了 AI 应用落地常见的几个关键思想。

### 16.1 分层

```text
API 层
service 层
agent 层
tools 层
```

每层只做自己的事。

这样代码不会全部堆在一个文件里。

### 16.2 工具调用

Agent 不是什么都自己做。

它先判断用户意图，然后选择工具。

这比单纯让大模型自由回答更可控。

### 16.3 结构化输出

意图识别要求大模型返回 JSON。

这样程序才能稳定解析。

AI 工程里，不要只依赖自然语言，要尽量让模型输出结构化数据。

### 16.4 RAG

菜品推荐不是让大模型凭空编。

而是先从向量数据库检索真实菜品，再让模型基于真实数据回答。

这能减少幻觉。

### 16.5 兜底机制

大模型可能返回错误格式。

所以项目做了：

```text
清洗 JSON
校验字段
重试
关键词兜底
```

这是 AI 项目从 demo 走向可用系统的重要步骤。

## 17. 需要注意的地方

### 17.1 API Key 不应该写死在代码里

`pinecone_tool.py` 和 `amap_tool.py` 里目前有默认 API Key。

真实项目里不建议这么做。

更好的方式是只从 `.env` 读取：

```python
os.getenv("PINECONE_API_KEY")
os.getenv("AMAP_API_KEY")
```

不要把密钥提交到代码仓库。

### 17.2 `/chat` 更适合用 POST

当前代码里：

```python
@app.get("/chat")
```

但它接收的是请求体 `ChatRequest`。

真实项目中更推荐：

```python
@app.post("/chat")
```

因为用户问题属于请求体数据，不适合放 GET 请求体中。

### 17.3 菜品向量库需要先同步

菜品推荐依赖 Pinecone。

如果 Pinecone 里没有菜单向量，`menu_inquery` 就检索不到菜品。

上线前需要先执行菜单同步逻辑：

```python
pinecone_input(menu_data=None, clear_existing=True)
```

### 17.4 配送功能依赖商家坐标

`.env` 中必须配置：

```text
MERCHANT_LONGITUDE
MERCHANT_LATITUDE
DELIVERY_RADIUS
```

否则无法计算商家到用户地址的距离。

## 18. 一句话总结

这个项目的核心不是“调用一个大模型回答问题”，而是：

```text
用 FastAPI 提供接口，
用 Agent 判断用户意图，
用工具完成确定性业务，
用 RAG 让菜品推荐基于真实菜单，
用高德地图完成配送距离判断。
```

你真正要掌握的是这条主线：

```text
请求进来
  -> 判断意图
  -> 选择工具
  -> 工具查真实数据
  -> 大模型组织语言
  -> 返回给用户
```

掌握这条线以后，你就可以把这个项目扩展成更完整的系统，比如：

```text
下单系统
订单查询
会员积分
支付
用户画像推荐
多轮对话记忆
后台菜单管理
```

