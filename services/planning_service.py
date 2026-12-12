from datetime import datetime,timedelta
from typing import Any


def sort_tasks(tasks:list[dict[str,Any]])->list[dict[str,Any]]:
    """根据优先级和截止时间排序：优先级数字越小，优先级为高，有截止时间的任务优先考虑"""
    def sort_key(task):
        deadline=task.get("deadline")
        return (
            task.get("priority",3),
            deadline is None,
            deadline or datetime.max
        )
    return sorted(tasks,key=sort_key)

def calculate_sche(
        tasks:list[dict[str,Any]],
        start_time:datetime
)->dict[str,Any]:
    """根据任务耗时生成初步事件安排"""

    ordered_tasks=sort_tasks(tasks)
    current_time=start_time
    sched=[]
    validation_issues=[]
    for task in ordered_tasks:
        duration=task.get("estimated_dur",30)
        end_time=current_time+timedelta(minutes=duration)
        deadline=task.get("deadline")
        if isinstance(deadline,str):
            deadline=datetime.fromisoformat(deadline)

        if deadline and end_time>deadline:
            validation_issues.append(
                f"任务「{task['title']}」预计完成时间"
                f"{end_time}，超过截止时间{deadline}"
            )
        sched.append({
            "task_id": task.get("task_id"),
            "title": task["title"],
            "category": task["category"],
            "start_time": current_time.isoformat(),
            "end_time": end_time.isoformat(),
            "duration": duration,
            "status": "planned"
        })
        current_time=end_time
    return {
        "schedule":sched,
        "total_duration":int(current_time-start_time).total_seconds() / 60,
        "validation_issues":validation_issues

    }