from pydantic import BaseModel, Field


class PlaceCandidate(BaseModel):
    """
    统一地点候选数据结构。

    不直接依赖高德地图原始返回结构，
    方便后续更换地图服务商。
    """

    place_id: str = Field(description="地点唯一标识")
    name: str = Field(description="地点名称")
    address: str | None = Field(default=None, description="详细地址")

    location: str | None = Field(
        default=None,
        description="经纬度，格式为 longitude,latitude",
    )

    distance: int | None = Field(
        default=None,
        description="地图接口返回的距离，单位米；未知时为空"
    )

    category: str | None = Field(
        default=None,
        description="地点所属类别",
    )

    tel: str | None = Field(
        default=None,
        description="联系电话",
    )

    matched_keyword: str | None = Field(
        default=None,
        description="匹配的任务搜索关键词",
    )

    task_index: int | None = Field(
        default=None,
        description="关联的任务索引",
    )