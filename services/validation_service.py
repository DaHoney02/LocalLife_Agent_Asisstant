from typing import Any


class InformationCheckService:
    """
    生活事务信息完整性检查服务。

    负责：
    1. 检查任务是否具备执行所需的基本信息。
    2. 识别阻断流程的缺失信息。
    3. 识别非阻断性信息缺失。
    4. 生成需要向用户提出的追问。
    """

    def check(
        self,
        tasks: list[dict[str, Any]],
        start_location: str | None = None,
        start_time: str | None = None,
        total_budget: str | None = None,
    ) -> dict[str, Any]:

        blocking_questions = []
        non_blocking_warnings = []
        missing_fields = []

        # 1. 检查是否提取到任务
        if not tasks:
            return {
                "is_complete": False,
                "missing_fields": ["tasks"],
                "blocking_questions": ["请描述一下你需要处理哪些生活事务。"],
                "non_blocking_warnings": [],
            }

        # 2. 检查任务关键词
        for index, task in enumerate(tasks, start=1):
            keyword = task.get("keyword")

            if not keyword or not str(keyword).strip():
                missing_fields.append(f"tasks[{index - 1}].keyword")
                blocking_questions.append(
                    f"第 {index} 项任务还不清楚具体要做什么，请补充一下。"
                )

        # 3. 检查地点信息
        has_task_location = any(
            task.get("location") and str(task["location"]).strip()
            for task in tasks
        )

        has_start_location = bool(
            start_location and start_location.strip()
        )

        if not has_task_location and not has_start_location:
            missing_fields.append("location")
            blocking_questions.append(
                "请告诉我希望在哪个城市或区域处理这些事务？"
            )

        # 4. 非阻断性信息检查
        if not start_time:
            non_blocking_warnings.append(
                "尚未提供具体开始时间，暂时无法精确安排任务时间。"
            )

        if not total_budget:
            non_blocking_warnings.append(
                "尚未提供预算，暂时无法判断整体费用是否超出预算。"
            )

        # 5. 检查起点
        if not has_start_location:
            non_blocking_warnings.append(
                "尚未提供出发地点，后续路线规划可能需要补充起点。"
            )

        return {
            "is_complete": len(blocking_questions) == 0,
            "missing_fields": missing_fields,
            "blocking_questions": blocking_questions,
            "non_blocking_warnings": non_blocking_warnings,
        }