import json.decoder
import logging
import os
from dotenv import load_dotenv
# 定位到 smart_diancan/.env（相对于本文件所在目录）
_this_dir = os.path.dirname(os.path.abspath(__file__))
_project_dir = os.path.dirname(_this_dir)  # smart_diancan/
load_dotenv(os.path.join(_project_dir, ".env"))
from typing import Dict, Any, Optional, Literal, Union
import requests
from requests.adapters import HTTPAdapter
from urllib3 import Retry
from dataclasses import dataclass




PathInputModel=Literal["1","2","3"]
PathMode=Literal["walking","electrobike","driving"]

class PathModelConvert:
    """把前端/API 传入的配送模式编号转换成高德接口需要的字符串。"""
    Model_Mapping={
        "1":"walking",
        "2":"electrobike",
        "3":"driving"
    }
    @classmethod
    def to_model(cls,input_model:Union[PathInputModel])->PathMode:
        if input_model in cls.Model_Mapping:
            return cls.Model_Mapping[input_model]
        else:
            raise ValueError(f"<不支持这种路径>{input_model}")



@dataclass
class AmapConfig:
    """高德地图相关配置。

    MERCHANT_LONGITUDE / MERCHANT_LATITUDE 是商家坐标。
    DELIVERY_RADIUS 是配送半径，单位是公里。
    DEFAULT_PATH_MODE 是默认路线模式，比如 "2" 表示电动车。
    """
    AMAP_API_KEY :str = os.environ.get("AMAP_API_KEY","30a999c1d1b36ea56913e5b8aeece266")
    MERCHANT_LONGITUDE:str = os.environ.get("MERCHANT_LONGITUDE")
    MERCHANT_LATITUDE:str = os.environ.get("MERCHANT_LATITUDE")
    DELIVERY_RADIUS:int = int(os.environ.get("DELIVERY_RADIUS", "5"))
    DEFAULT_PATH_MODE = os.environ.get("DEFAULT_PATH_MODE", "2")


    def __post_init__(self):
        if self.AMAP_API_KEY is None:
            raise ValueError("AMAP_API_KEY 的值为空")






def creat_session_with_retries():
    """创建带重试能力的 requests.Session。

    外部 HTTP 服务可能会临时超时或返回 5xx。
    这里统一加重试，能让配送查询更稳定。
    """
    #挂载重试机制到请求上面

    #创建session对象
    session = requests.Session()

    #定义重试机制
    retry_rule = Retry(
        total=3,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504, 505],
    )

    #创建httpadapter(定义http行为)
    adapter = HTTPAdapter(max_retries=retry_rule)

    #将适配器挂载到session上面
    session.mount("http://", adapter)
    session.mount("https://", adapter)

    return session

def safe_request(base_url:str,params:dict) -> Optional[Dict]:    #发送http请求
    """统一发送 HTTP 请求，并把异常处理集中在这里。"""

    # 获取到带重试机制的session对象
    session = creat_session_with_retries()
    try:
        #发送请求
        response = session.get(url=base_url,params=params,timeout=10)

        response.raise_for_status()#遇到400-600状态码都抛异常
        return response.json()
    except requests.exceptions.SSLError as e:
        try:
            http_request_url = base_url.replace("https","http")
            response = session.get(url=http_request_url,params=params,timeout=10)
            response.raise_for_status()#遇到400-600状态码都抛异常
            return response.json()
        except requests.exceptions.RequestException as e:
            logging.error("http请求发送失败")
            raise requests.exceptions.RequestException(f"http请求发送失败{e}")

    except requests.exceptions.RequestException as e:
        logging.error("http请求发送失败")
        raise requests.exceptions.RequestException(f"http请求发送失败{e}")
    except json.decoder.JSONDecodeError as e:
        logging.error("json解析响应结果失败")
        raise json.decoder.JSONDecodeError(f"json<反序列失败>原因：{e}")


def geocode_address(address:str)->Dict[str, Any]:
    """把用户输入的中文地址转换成经纬度。

    例如：
    "武汉大学" -> "114.xxx,30.xxx"

    后续计算距离时，高德路径规划接口需要经纬度，而不是中文地址。
    """
    try:
        #构建请求URL
        request_url = "https://restapi.amap.com/v3/geocode/geo"
        #构建请求param
        params = {
            "address": address,
            "key":os.getenv("AMAP_API_KEY","30a999c1d1b36ea56913e5b8aeece266"),
        }
        #发送请求得到结果response
        response = safe_request(request_url,params)

        #处理结果
        #失败
        if response["status"] != "1":
            return {
                "status": False,
                "message": response["info"]
            }

        #成功
        gecodes = response["geocodes"]
        if not gecodes:
            return {
                "status": False,
                "message": f"无法找到地址「{address}」的地理信息，请检查地址是否正确"
            }
        return {
            "formatted_address": gecodes[0]["formatted_address"],
            "location": gecodes[0]["location"],
            "status": True,
        }

    except Exception as e:
        logging.error("调用高德地图api失败")
        raise e




config = AmapConfig()


def calculate_distance(origin_location:str,destination_location:str,path_model_input:PathInputModel or None)->Dict[str, Any]:
    """根据起点、终点和交通方式计算路线距离。"""
    try:
        #校验高德相关的apikey
        if  config.AMAP_API_KEY is None:
            raise ValueError("AMAP_API_KEY不存在")
        #构建baseurl
        inner_model = PathModelConvert.to_model(path_model_input)
        path_endpoint={
            "walking":"https://restapi.amap.com/v5/direction/walking",
            "driving":"https://restapi.amap.com/v5/direction/driving",
            "electrobike":"https://restapi.amap.com/v5/direction/electrobike",
        }

        #构建参数param
        params={
            "key":config.AMAP_API_KEY,
            "origin":origin_location,
            "destination":destination_location,
        }
        if inner_model =="driving":
            params["show_fields"]="cost"
        #发送请求
        response = safe_request(path_endpoint[inner_model],params)

        #处理结果
        if response["status"] != "1":
            return {
                "status": False,
                "message": response["info"]
            }
        path = response["route"]["paths"][0]
        duration =path["duration"] if inner_model == "electrobike" else path["cost"]["duration"]
        return {
            "distance": int(path["distance"]),
            "duration": duration,
            "status": response["status"],
        }
    except Exception as e:
        logging.error("调用高德地图api路径规划失败")
        raise e


def check_delivery_range(address:str,path_model_input:PathInputModel=None)->Dict[str, Any]:
    """配送范围检查主流程。

    1. 地址解析：把用户地址转成经纬度。
    2. 距离计算：商家坐标 -> 用户坐标。
    3. 范围判断：距离 <= DELIVERY_RADIUS 就认为可以配送。
    """
    try:
        geocode_result = geocode_address(address)   #得到目的地的经纬度
        if not geocode_result["status"]:
            return {
                "status": False,
                "message": geocode_result["message"]
            }
        origin_location = f"{config.MERCHANT_LONGITUDE},{config.MERCHANT_LATITUDE}"   #得到起始地址的经纬度
        # 优先使用调用方传入的配送模式；没传时再使用 .env 中的默认模式。
        selected_path_model = path_model_input or config.DEFAULT_PATH_MODE
        calculate_distance_result = calculate_distance(origin_location,geocode_result["location"],path_model_input=selected_path_model)
        # 如果默认模式（电动车）失败，尝试驾车模式作为回退
        if not calculate_distance_result["status"]:
            calculate_distance_result = calculate_distance(origin_location,geocode_result["location"],path_model_input="3")
        if not calculate_distance_result["status"]:
            return {
                "status": False,
                "message": calculate_distance_result["message"]
            }
        distance = calculate_distance_result["distance"]/1000
        in_range = distance <=config.DELIVERY_RADIUS
        return {
            "status":"success",
            "in_range": in_range,
            "distance": distance,
            "duration": calculate_distance_result["duration"],
            "formatted_address":geocode_result["formatted_address"],
            "message": (
                f"配送地址：{geocode_result['formatted_address']}\n"
                f"配送距离：{distance:.2f}公里\n"
                f"配送状态：{'在配送范围内' if in_range else '不在配送范围内'}"
            )
        }
    except Exception as e:
        logging.error(f"配送服务查询失败{e}")
        raise e


if __name__ == '__main__':
    # print(calculate_distance("118.787922,31.917670","116.376890,40.10024","3"))
    test_address = "河海大学常州校区"
    print("测试骑行\n")
    result = check_delivery_range(test_address,path_model_input="2")
    minutes = int(result['duration'])/60
    seconds = int(result["in_range"])%60
    print(f"步行的距离是：{result['distance']}公里 时间：{result['duration']}秒({minutes}分{seconds}秒)")
    print("\n")
    print(f"是否在配送范围内{result['message']}")

























