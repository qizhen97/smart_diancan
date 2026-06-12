import json
import logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
import time
from json import JSONDecodeError
from typing import Dict,Any,Optional,Union

from smart_diancan.tools.llm_tool import llm_call
from smart_diancan.agent.mcp import general_inquiry,menu_inquery,delivery_check_tool


class SmartRestaurantAssistant:
    """智能餐厅助手的调度中心。

    这个类不直接回答所有问题，而是先做一件更重要的事：
    判断用户问题属于哪一类，然后选择对应的工具。

    可以把它理解成一个简化版 Agent：
    用户问题 -> 大模型判断意图 -> 得到 tool_name + format_query -> 调用工具 -> 返回结果。
    """
    def __init__(self):
         # 工具注册表：key 是大模型需要返回的工具名，value 是真实可调用的 LangChain tool。
         # 以后想扩展能力，比如“查订单”“查会员积分”，就在这里新增工具映射。
         self.tool = {
             "general_inquiry":general_inquiry,
             "menu_inquiry":menu_inquery,
             "delivery_check_tool":delivery_check_tool,
         }
         # 大模型返回 JSON 可能会失败，所以设置重试间隔和最大重试次数。
         self.backoff = 1
         self.max_retries = 3
         # 这段 system instruction 是整个意图识别的关键。
         # 它要求大模型只返回 JSON，这样程序才能稳定 json.loads。
         self.instruction = """你是一个智能餐厅助手的意图分析器。
请分析用户问题意图，并且选择最合适的工具来处理：

工具说明：
1. general_inquiry: 处理餐厅常规咨询（营业时间、地址、电话、优惠活动、预约等）
2. menu_inquiry: 处理智能菜品推荐和咨询（推荐菜品、介绍菜品、询问菜品信息、点餐等）
3. delivery_check_tool: 处理配送范围检查（查询某个地址是否在配送范围内、能否送达等）

你必须严格按照以下JSON格式返回，不要包含任何其他文字：
{
    "tool_name": "工具名称",
    "format_query": "处理后的用户问题"
}

正确示例：
用户："你们几点营业？" -> {"tool_name": "general_inquiry", "format_query": "营业时间"}
用户："推荐川菜系列的菜品" -> {"tool_name": "menu_inquiry", "format_query": "推荐川菜"}
用户："能送到武汉大学吗？" -> {"tool_name": "delivery_check_tool", "format_query": "武汉大学"}

重要规则：
- 只返回纯JSON，不要有任何额外字符和解释
- 确保JSON格式完全正确
- tool_name必须是以下之一：general_inquiry, menu_inquiry, delivery_check_tool
- format_query要简洁明了地概括用户问题

记住：如果你错误的选择工具，系统将会出现崩溃。"""


    def clean_llm_response(self, response:str):
        """清洗大模型返回内容，只保留 JSON 部分。

        为什么需要这个函数：
        大模型有时会返回 ```json ... ``` 代码块，或者在 JSON 前后加解释文字。
        但后面的 json.loads 只能吃纯 JSON 字符串，所以这里要做容错清洗。
        """
        if response.startswith("```json"):
            response = response[7:]
        if response.endswith("```"):
            response = response[:-3]

        start_index = response.find("{")
        end_index = response.rfind("}")
        if start_index != -1 and end_index != -1:
            response = response[start_index:end_index+1]
            return response
        raise ValueError("他不是一个有效的json格式数据")

    def _analyze_intention(self, user_query:str,log_err:Optional[str] = None)->Dict[str,Any]:
        """调用大模型做一次意图识别。

        返回示例：
        {"tool_name": "menu_inquiry", "format_query": "推荐川菜"}

        这里会做两层校验：
        1. JSON 中必须有 tool_name 和 format_query。
        2. tool_name 必须存在于 self.tool 注册表。
        """
        instruction = self.instruction
        if log_err:
            instruction += f"上次解析失败，原因{log_err}请你根据原因再解析一次"
        llm_response_str = llm_call(user_query,instruction)
        clean_response = self.clean_llm_response(llm_response_str)
        llm_response = json.loads(clean_response)
        if not all(key in llm_response for key in ["tool_name","format_query"]):
            raise ValueError("无效工具信息")
        if llm_response['tool_name'] not in self.tool:
            raise ValueError("无效工具信息")
        return llm_response


    def _analyse_intention_fallback(self,user_query:str)->Dict[str,Any]:
        """兜底意图识别。

        如果大模型连续几次都没有返回合法 JSON，就用关键词规则兜底。
        这类兜底非常适合真实工程：AI 不稳定时，系统至少还能给出基本响应。
        """
        logger.info("使用兜底方案")
        delivery_keywords = ["配送","送到","送达","送货","外卖","地址","区域","范围"]
        menu_keywords = ["菜单","菜品","推荐","点单","招牌","特色","什么好吃","有什么菜"]

        if any(keywords in user_query for keywords in delivery_keywords):
            return {"tool_name":"delivery_check_tool","format_query":user_query}
        elif any(keywords in user_query for keywords in menu_keywords):
            return {"tool_name":"menu_inquiry","format_query":user_query}

        else:
            return {"tool_name":"general_inquiry","format_query":user_query}



    def analyse_intention_with_retry(self, user_query:str)->Dict[str,Any]:
        """带重试的意图识别入口。

        先尝试让大模型输出结构化 JSON；
        如果失败，则把失败原因拼回 prompt，让大模型自我修正；
        多次失败后再进入关键词兜底。
        """
        log_err = None
        for i in range(self.max_retries):
            try:
                llm_response = self._analyze_intention(user_query,log_err)
                logger.info("解析数据成功")
                return llm_response
            except(ValueError,JSONDecodeError) as e:
                log_err = str(e)
                logger.info(f"进行第{i+1}次重试")
                if i < self.max_retries-1:
                    time.sleep(self.backoff)
        logger.error("重试次数已达最大")

        #走降级处理
        return self._analyse_intention_fallback(user_query)




    def execute_tool(self,tool_name:str,tool_param:str)->Union[Dict[str,Any],str]:
        """根据工具名调用真正的业务工具。

        LangChain 的 @tool 对象需要通过 .invoke(...) 调用。
        不同工具需要的参数不同，所以这里按 tool_name 分支组装参数。
        """
        try:
            if self.tool[tool_name] is None:
                raise ValueError(f"工具不可用")
            #常规问题质询
            tool_obj =self.tool[tool_name]
            if tool_name == "general_inquiry":
                tool_result = tool_obj.invoke({"query":tool_param,"context":""})
            elif tool_name == "menu_inquiry":
                tool_result = tool_obj.invoke({"query":tool_param})
            else:
                tool_result = tool_obj.invoke({"address":tool_param,"travel_model":"2"})

            return tool_result
        except Exception as e:
            raise Exception(f"查询功能不可用{e}")

    def invoke(self,user_query:str):
        """对外暴露的主流程。

        这是 assistant 最值得你背下来的代码顺序：
        1. analyse_intention_with_retry：先判断该用哪个工具。
        2. execute_tool：把格式化后的问题交给工具。
        3. return：把工具结果返回给 service/API。
        """
        #1分析用户意图（找工具）
        structured_too = self.analyse_intention_with_retry(user_query)
        #获取工具名称
        tool_name = structured_too['tool_name']
        too_param = structured_too['format_query']
        #2调用工具
        tool_result = self.execute_tool(tool_name,too_param)
        print(f"工具名称{tool_name}<工具参数>{too_param}")
        #返回结果
        return tool_result




def chat_with_assistant(user_query:str):
    """service 层调用的函数。

    这里每次请求都会创建一个 SmartRestaurantAssistant 实例。
    如果以后要优化性能，可以考虑把 assistant 做成全局单例。
    """
    try:
        assist = SmartRestaurantAssistant()
        assistant_response = assist.invoke(user_query)
        print(f"兄助手的回复{assistant_response}")
    except Exception as e:
        raise Exception(f"工具内部故障不可用{e}")

    return assistant_response

if __name__ == '__main__':
    chat_with_assistant(user_query="推荐鲁菜菜品")


