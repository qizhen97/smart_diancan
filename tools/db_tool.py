import os
import mysql.connector
from dotenv import load_dotenv
load_dotenv()
from typing import Dict,List,Any
import logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)



class DataBaseConnection:
    """MySQL 连接管理器。

    这个类把“连接数据库、创建游标、关闭连接”封装起来。
    下面实现了 __enter__ 和 __exit__，所以可以写：

        with DataBaseConnection() as db:
            db.cursor.execute(...)

    with 代码块结束后会自动关闭连接，避免忘记 close。
    """


    def __init__(self):
        # 读取数据库配置。第二个参数是默认值，方便本地开发。
        self.host = os.getenv("MYSQL_HOST", "localhost")
        self.port = os.getenv("MYSQL_PORT", "3306")
        self.user = os.getenv("MYSQL_USER_NAME", "root")
        self.password = os.getenv("MYSQL_USER_PASSWORD", "123456")
        self.db_name = os.getenv("MYSQL_DB_NAME", "menu")

        self.connection = None
        self.cursor = None

    def initialize_connection(self)->bool:
        """建立 MySQL 连接，并创建字典游标。"""
        try:
            self.connection = mysql.connector.connect(user=self.user,
                                                      host=self.host,
                                                      port=self.port,
                                                      password=self.password,
                                                      database=self.db_name,
                                                      charset='utf8')

            self.cursor = self.connection.cursor(dictionary=True)#执行sql语句但会结果

            logger.info(f"数据库{self.db_name}连接成功")
            return True

        except mysql.connector.Error as e:
            logger.error(f"数据据库{self.db_name}链接失败，初始化失败:{e}")
            return False



    def disconnect_connection(self)->bool:
         """关闭游标和数据库连接。"""
         try:
             if self.cursor:
                 self.cursor.close()#游标对象关闭
                 self.cursor = None

             if self.connection and self.connection.is_connected():
                 self.connection.close()
                 self.connection = None

             logger.info(f"<数据库>{self.db_name}<关闭成功>")
             return True


         except mysql.connector.Error as e:
             logger.error(f"数据库{self.db_name}关闭失败:{e}")
             return False


    def __enter__(self):
        if self.initialize_connection():
            logger.info("数据库初始化成功")
            return self
        else:
            raise Exception

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.disconnect_connection()
        if exc_type:
            logger.error(f"<执行代码出现异常>{exc_tb}")

        return False


def get_all_meau_items() -> str:  # 注意这里我把返回值注释改成了 str，因为你最后 join 成了字符串
    """把所有可用菜品查询出来，并拼成一段长文本。

    这个函数主要给向量库使用：
    菜品表 -> 文本 -> 切片 -> embedding -> Pinecone。
    """
    try:
        with DataBaseConnection() as db:
            query_sql = """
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
                        """
            db.cursor.execute(query_sql)
            menu_items = db.cursor.fetchall()

            if not menu_items:
                logger.error("<当前无可用的菜品>")
                return "当前无可用的菜品"

            menu_items_string = []

            for item in menu_items:
                # 修复1：使用字典的 .get() 方法
                spice_level_mapping = {0: "不辣", 1: "微辣", 2: "中辣", 3: "重辣"}
                format_spice_level = spice_level_mapping.get(item.get('spice_level'), "暂无辣度级别")

                # 格式化素菜
                format_is_vegetarian = "是" if item.get('is_vegetarian') else "否"

                # 格式化菜品描述
                format_description = item.get('description') if item.get('description', "").strip() else "暂无描述"

                # 格式化主要食材 (修改了“石材”的错别字)
                format_main_ingredients = item.get('main_ingredients') if item.get('main_ingredients',
                                                                                   "").strip() else "暂无主要食材"

                # 格式化过敏原
                format_allergens = item.get('allergens') if item.get('allergens', "").strip() else "暂无过敏原"

                # 修复2：将 item() 全部改为 item.get()
                menu_item_string = (f"菜品ID: {item.get('id')} | "
                                    f"菜品名称: {item.get('dish_name')} | "
                                    f"价格: {item.get('price', 0):.2f} | "
                                    f"菜品描述: {format_description} | "
                                    f"分类: {item.get('category')} | "
                                    f"辣度: {format_spice_level} | "
                                    f"口味: {item.get('flavor')} | "
                                    f"主要食材: {format_main_ingredients} | "
                                    f"素食: {format_is_vegetarian} | "
                                    f"过敏原: {format_allergens}")

                menu_items_string.append(menu_item_string)

            # 修复3：将 logger 和 return 移出 for 循环
            logger.info(f"查询菜品信息成功，共查询到 {len(menu_items)} 条菜品。")
            return "\n".join(menu_items_string)

    except Exception as e:
        logger.error(f"<<查询数据库结果失败>> {e}")
        return "查询数据库结果失败"


def get_menu_item()->List[Dict[str, Any]]:
    """查询所有可用菜品，并返回适合 API 输出的结构化列表。

    和 get_all_meau_items 的区别：
    - get_all_meau_items 返回字符串，服务于向量化。
    - get_menu_item 返回 List[Dict]，服务于 /menu/list 接口。
    """
    try:
        with DataBaseConnection() as db:
            query_sql = """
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
                        """
            db.cursor.execute(query_sql)
            menu_items = db.cursor.fetchall()

            if not menu_items:
                logger.error("暂无菜品信息")
                return []
            menu_items_string = []
            for item in menu_items:
                # 辣度等级转换
                spice_levels = {0: "不辣", 1: "微辣", 2: "中辣", 3: "重辣"}
                spice_text = spice_levels.get(item['spice_level'], "未知")

                # 处理数据
                processed_item = {
                    "id": item['id'],
                    "dish_name": item['dish_name'],
                    "price": float(item['price']),
                    "formatted_price": f"¥{item['price']:.2f}",
                    "description": item['description'] or "暂无描述",
                    "category": item['category'],
                    "spice_level": item['spice_level'],
                    "spice_text": spice_text,
                    "flavor": item['flavor'] or "暂无口味",
                    "main_ingredients": item['main_ingredients'] or "暂无主要食材",
                    "cooking_method": item['cooking_method'] or "暂无烹饪方法",
                    "is_vegetarian": bool(item['is_vegetarian']),
                    "vegetarian_text": "是" if item['is_vegetarian'] else "否",
                    "allergens": item['allergens'] if item['allergens'] and item['allergens'].strip() else "暂无过敏原",
                    "is_available": bool(item['is_available'])
                }
                menu_items_string.append(processed_item)

            logger.info(f"查询菜品信息成功，菜品个数 {len(menu_items)} ")
            return menu_items_string

    except Exception as e:
        logger.error(f"查询菜品信息失败 {e}")
        return []

if __name__ == '__main__':
    # res = get_all_meau_items()
    res = get_menu_item()
    for index, item in enumerate(res,1):
        print(f"{index}. {item}")






