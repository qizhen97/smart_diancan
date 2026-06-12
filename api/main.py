from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List,Optional
import logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

from smart_diancan.tools.amap_tool import PathInputModel

# FastAPI 的 app 对象就是整个 Web 服务的入口。
# run.py 中的 uvicorn.run(app, ...) 会把这个对象启动成一个 HTTP 服务。
app = FastAPI(title="智能点餐小助手", description="智能点餐小助手,主要提供三个接口")

@app.get("/")
def hello_world():
    return {"Hello":" World!"}


@app.get("/healthy")
def healthy():
    return {"status":"ok"}


class MenuListResponse(BaseModel):
    """菜单列表接口的统一响应格式。"""
    success: bool
    menu_items: List[dict]
    count: int
    message: str

class DeliveryResponse(BaseModel):
    """配送范围接口的统一响应格式。"""
    success: bool
    in_range: bool = False
    distance: float = 0.0
    formatted_address: str = ""
    duration: float = 0.0
    message: str
    travel_model: Optional[PathInputModel] = None
    input_address: str = ""


class DeliveryRequest(BaseModel):
    """配送范围接口的请求体。"""
    address: str
    travel_model: PathInputModel

class ChatResponse(BaseModel):
    """智能聊天接口的统一响应格式。

    response 用于普通文本回复；recommendation/menu_ids 用于菜品推荐结果。
    注意：Optional 字段如果不写默认值，在 Pydantic v2 中仍然是必填字段，
    所以这里显式设置为 None，接口返回时就可以只返回其中一类字段。
    """
    success: bool
    query: str
    response: Optional[str] = None
    recommendation: Optional[str] = None
    menu_ids: Optional[List[str]] = None


class ChatRequest(BaseModel):
    query: str


@app.get("/chat", response_model=ChatResponse)
async def chat_endpoint(request:ChatRequest):
    """智能对话接口。

    整体链路：
    1. 接收用户 query。
    2. 调用 service 层的 smart_chat。
    3. assistant 先判断用户意图，再选择具体工具执行。
    4. 根据工具结果组装 HTTP 响应。

    真实项目里更常见的写法是 @app.post("/chat")，因为这里需要请求体。
    当前保留 GET 是为了尽量贴近原项目结构。
    """
    try:
        from smart_diancan.service.diancan_service import smart_chat
        result = smart_chat(request.query)
        if isinstance(result, dict) and "recommendation" in result and "menu_ids" in result:
            return ChatResponse(
                success=True,
                query=request.query,
                recommendation=result["recommendation"],
                menu_ids=result["menu_ids"],
            )
        else:
            return ChatResponse(
                success=True,
                query=request.query,
                response=str(result),
            )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"智能对话失败类型{str(e)}")




@app.get("/menu/list",response_model=MenuListResponse)
async  def menu_list_endpoint():
    """返回数据库中的可用菜品列表。"""
    from smart_diancan.service.diancan_service import get_menu
    menu = get_menu()
    if not menu:
        return MenuListResponse(
            success=False,
            menu_items=[],
            count=0,
            message="查询菜品信息失败"
        )
    return MenuListResponse(
        success=True,
        menu_items=menu,
        count=len(menu),
        message=f"查询菜品信息成功，共{len(menu)}个菜品"
    )

@app.post("/delivery",response_model=DeliveryResponse)
async  def delivery_endpoint(delivery: DeliveryRequest):
    """检查某个地址是否在配送范围内。"""
    try:
        from smart_diancan.service.diancan_service import check_delivery_range
        # DeliveryRequest 中字段名是 travel_model，不是 model。
        # 这里传给 service 层后，service 再调用高德地图工具。
        check_delivery_range_response = check_delivery_range(delivery.address, delivery.travel_model)
        if check_delivery_range_response["status"]!="success":
            return DeliveryResponse(
                success=False,
                in_range=False,
                distance=0.0,
                formatted_address=delivery.address,
                duration=0.0,
                message=check_delivery_range_response["message"],
                travel_model=delivery.travel_model,
                input_address=delivery.address
            )
        return DeliveryResponse(
            success=True,
            in_range=check_delivery_range_response['in_range'],
            distance=check_delivery_range_response['distance'],
            formatted_address=check_delivery_range_response['formatted_address'],
            duration=check_delivery_range_response['duration'],
            message=check_delivery_range_response["message"],
            travel_model=delivery.travel_model,
            input_address=delivery.address
        )
    except Exception as e:
        logger.error(f"查询配送范围失败{e}")
        return DeliveryResponse(
            success=False,
            message=f"查询配送范围失败{e}",
            travel_model=delivery.travel_model,
            input_address=delivery.address
        )
