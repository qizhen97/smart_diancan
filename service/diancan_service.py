from smart_diancan.tools.amap_tool import PathInputModel


def get_menu():
    """获取菜单列表。

    service 层不直接写 SQL，而是调用 tools/db_tool.py。
    这样 API 层只关心“我要菜单”，不用知道菜单来自 MySQL、缓存还是别的服务。
    """
    from smart_diancan.tools.db_tool import get_menu_item
    menu = get_menu_item()
    return menu

def check_delivery_range(address:str,model:PathInputModel):
    """检查配送范围。

    参数从 API 层传进来，真正的高德地图调用在 tools/amap_tool.py 中完成。
    """
    from smart_diancan.tools.amap_tool import check_delivery_range
    return check_delivery_range(address,model)

def smart_chat(user_query:str):
    """智能对话入口。

    API 层调用这个函数后，就进入 agent/assistant.py：
    assistant 会分析用户意图，并选择普通问询、菜品推荐或配送查询工具。
    """
    from smart_diancan.agent.assistant import chat_with_assistant
    return  chat_with_assistant(user_query)
