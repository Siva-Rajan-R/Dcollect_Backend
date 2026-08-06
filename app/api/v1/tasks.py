from fastapi import APIRouter, Depends, HTTPException, status
from typing import Any, List
from app.api.deps import get_current_active_user
from app.schemas.user import UserInDB
from app.schemas.task import TaskCreate, TaskUpdate, Task
from app.db.mongodb import db
from bson import ObjectId
import datetime

router = APIRouter()

@router.post("/", response_model=Task)
async def create_task(
    *,
    task_in: TaskCreate,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    member = await db.db.members.find_one({
        "workspace_id": task_in.workspace_id,
        "user_id": current_user.id
    })
    if not member:
        raise HTTPException(status_code=403, detail="Not a member of this workspace")

    new_task = task_in.dict()
    new_task["created_by"] = current_user.id
    new_task["created_at"] = datetime.datetime.utcnow()
    new_task["updated_at"] = datetime.datetime.utcnow()

    res = await db.db.tasks.insert_one(new_task)
    created = await db.db.tasks.find_one({"_id": res.inserted_id})
    if created:
        created["_id"] = str(created["_id"])

        sender_name = getattr(current_user, "name", None) or getattr(current_user, "full_name", None) or (current_user.email.split("@")[0] if current_user.email else "User")
        task_title = created.get("title", "Untitled Task")
        from app.core.notifications_helper import create_and_broadcast_notification, parse_and_notify_mentions

        # Broadcast creation
        await create_and_broadcast_notification(
            workspace_id=task_in.workspace_id,
            title=f"New Task Created: '{task_title}'",
            message=f"{sender_name} created task '{task_title}'.",
            type="task_update",
            sender_name=sender_name,
            user_id=current_user.id,
            link=f"/tasks?taskId={created['_id']}"
        )

        # Assigned user targeted notification
        assigned_user_id = created.get("assigned_to") or created.get("assignee_id")
        if assigned_user_id and str(assigned_user_id) != str(current_user.id):
            await create_and_broadcast_notification(
                workspace_id=task_in.workspace_id,
                title=f"Task Assigned to You",
                message=f"{sender_name} assigned task '{task_title}' to you.",
                type="task_assigned",
                sender_name=sender_name,
                user_id=current_user.id,
                target_user_id=str(assigned_user_id),
                link=f"/tasks?taskId={created['_id']}"
            )

        # Scan text for @mentions
        task_text = f"{task_title} {created.get('description', '')}"
        await parse_and_notify_mentions(
            workspace_id=task_in.workspace_id,
            text=task_text,
            sender_name=sender_name,
            sender_user_id=current_user.id,
            context_title=task_title,
            link=f"/tasks?taskId={created['_id']}"
        )

    return Task(**created)

@router.get("/workspace/{workspace_id}", response_model=List[Task])
async def list_workspace_tasks(
    workspace_id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    member = await db.db.members.find_one({
        "workspace_id": workspace_id,
        "user_id": current_user.id
    })
    if not member:
        raise HTTPException(status_code=403, detail="Not a member of this workspace")

    cursor = db.db.tasks.find({"workspace_id": workspace_id})
    items = await cursor.to_list(length=200)
    for it in items:
        if "_id" in it:
            it["_id"] = str(it["_id"])
    return [Task(**it) for it in items]

@router.put("/{id}", response_model=Task)
async def update_task(
    id: str,
    task_in: TaskUpdate,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    try:
        task = await db.db.tasks.find_one({"_id": ObjectId(id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Task ID")

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    member = await db.db.members.find_one({
        "workspace_id": task["workspace_id"],
        "user_id": current_user.id
    })
    if not member:
        raise HTTPException(status_code=403, detail="Not authorized to edit this task")

    update_data = task_in.dict(exclude_unset=True)
    update_data["updated_at"] = datetime.datetime.utcnow()

    await db.db.tasks.update_one({"_id": ObjectId(id)}, {"$set": update_data})
    updated = await db.db.tasks.find_one({"_id": ObjectId(id)})
    if updated:
        updated["_id"] = str(updated["_id"])

        sender_name = getattr(current_user, "name", None) or getattr(current_user, "full_name", None) or (current_user.email.split("@")[0] if current_user.email else "User")
        task_title = updated.get("title", "Untitled Task")
        from app.core.notifications_helper import create_and_broadcast_notification, parse_and_notify_mentions

        # Broadcast update (status change or detail update)
        new_status = update_data.get("status")
        msg = f"{sender_name} updated status of '{task_title}' to '{new_status}'." if new_status else f"{sender_name} updated task '{task_title}'."
        await create_and_broadcast_notification(
            workspace_id=task["workspace_id"],
            title=f"Task Updated: '{task_title}'",
            message=msg,
            type="task_update",
            sender_name=sender_name,
            user_id=current_user.id,
            link=f"/tasks?taskId={id}"
        )

        # Check if assignee changed
        old_assignee = task.get("assigned_to") or task.get("assignee_id")
        new_assignee = update_data.get("assigned_to") or update_data.get("assignee_id")
        if new_assignee and str(new_assignee) != str(old_assignee) and str(new_assignee) != str(current_user.id):
            await create_and_broadcast_notification(
                workspace_id=task["workspace_id"],
                title="Task Assigned to You",
                message=f"{sender_name} assigned task '{task_title}' to you.",
                type="task_assigned",
                sender_name=sender_name,
                user_id=current_user.id,
                target_user_id=str(new_assignee),
                link=f"/tasks?taskId={id}"
            )

        # Scan text for @mentions
        task_text = f"{task_title} {update_data.get('description', '')}"
        await parse_and_notify_mentions(
            workspace_id=task["workspace_id"],
            text=task_text,
            sender_name=sender_name,
            sender_user_id=current_user.id,
            context_title=task_title,
            link=f"/tasks?taskId={id}"
        )

    return Task(**updated)

@router.delete("/{id}")
async def delete_task(
    id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    try:
        task = await db.db.tasks.find_one({"_id": ObjectId(id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Task ID")

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    member = await db.db.members.find_one({
        "workspace_id": task["workspace_id"],
        "user_id": current_user.id
    })
    if not member:
        raise HTTPException(status_code=403, detail="Not authorized to delete this task")

    await db.db.tasks.delete_one({"_id": ObjectId(id)})
    return {"status": "success", "message": "Task deleted successfully"}
