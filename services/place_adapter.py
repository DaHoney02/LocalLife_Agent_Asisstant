from tools.places import search_places


def amap_search_adapter(
    keyword: str,
    location: str | None = None,
):
    """
    将 LangChain Tool 适配为普通 Python 函数，
    供 PlaceSearchService 调用。
    """

    result = search_places.invoke({
        "keyword": keyword,
        "city": location or "",
    })

    if not isinstance(result,dict):
        raise TypeError("POI搜索结果格式异常")

    if result.get("status")!= "success":
        raise RuntimeError("POI搜索未成功")

    return result