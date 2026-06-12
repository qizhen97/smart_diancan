import os
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from dotenv import load_dotenv

_this_dir = os.path.dirname(os.path.abspath(__file__))
_project_dir = os.path.dirname(_this_dir)
load_dotenv(os.path.join(_project_dir, ".env"))


def llm_call(query: str, system_instruction: str):
    """统一的大模型调用函数。

    项目中所有需要 LLM 的地方都走这里：
    - assistant.py 用它做意图识别。
    - mcp.py 用它生成客服回复和菜品推荐。

    这样做的好处是：以后你要换模型、换 base_url、加日志或限流，只需要改这一个函数。
    """
    # 这些配置来自 smart_diancan/.env。
    # DASHSCOPE_API_BASE 一般是兼容 OpenAI 协议的服务地址。
    api_key = os.getenv("DASHSCOPE_API_KEY")
    api_base = os.getenv("DASHSCOPE_API_BASE")
    model_name = os.getenv("DASHSCOPE_MODEL_NAME")

    if not api_key or not api_base or not model_name:
        raise ValueError("配置信息不足")

    # 这里的 base_url 是为了解决你看到的 UserWarning
    llm = ChatOpenAI(
        model_name=model_name,
        api_key=api_key,
        base_url=api_base  # 注意：在较新版本中建议用 base_url 代替 api_base
    )
    # ChatPromptTemplate 把 system 和 human 两类消息组合起来。
    # system_instruction 控制模型角色和规则，query 是用户/业务问题。
    chat_prompt = ChatPromptTemplate.from_messages(
        [
            ("system", "{system_instruction}"),
            ("human", "{query}"),  # 修正拼写：huamn -> human
        ]
    )

    # 定义链
    # LangChain 中的 "|" 表示把 prompt 输出传给 llm，形成一条可执行链。
    chain = chat_prompt | llm

    # 执行链
    response = chain.invoke({"query": query, "system_instruction": system_instruction})

    return response.content


if __name__ == '__main__':
    # 修正参数位置：先传 query，再传 system_instruction
    llm_call("给我讲一个笑话", "你是一个搞笑助手")
