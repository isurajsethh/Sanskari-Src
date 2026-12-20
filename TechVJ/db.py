# Credit: Mr. Sanskari (@isurajsethh) | Base DB: VJ-Save-Restricted-Content
import time
from motor.motor_asyncio import AsyncIOMotorClient
from config import DB_URI, OWNER_ID


class Database:
    def __init__(self, uri):
        self.client = AsyncIOMotorClient(uri)
        self.database = self.client["MrSanskariBot"]
        self.col = self.database.users
        self.history_col = self.database.transfer_history
        self.queue_col = self.database.transfer_queue
        self.logs_col = self.database.activity_logs
        self.dups_col = self.database.duplicates

    async def setup(self):
        await self.col.create_index("id")
        await self.history_col.create_index([("owner_id", 1), ("created_at", -1)])
        await self.queue_col.create_index([("owner_id", 1), ("status", 1), ("created_at", 1)])
        await self.logs_col.create_index([("owner_id", 1), ("created_at", -1)])
        await self.dups_col.create_index([("owner_id", 1), ("fingerprint", 1)], unique=True)

    # Original user methods (preserved)
    async def add_user(self, id, name):
        await self.col.update_one({"id": int(id)}, {"$setOnInsert": {"name": name, "session": None}}, upsert=True)

    async def get_user(self, id):
        return await self.col.find_one({"id": int(id)}) or {}

    async def get_session(self, id):
        return (await self.get_user(id)).get("session")

    async def set_field(self, id, key, value):
        await self.col.update_one({"id": int(id)}, {"$set": {key: value}}, upsert=True)

    async def set_session(self, id, session):
        await self.set_field(id, "session", session)

    async def add_saved(self, id, count):
        await self.col.update_one({"id": int(id)}, {"$inc": {"saved": count}}, upsert=True)

    async def delete_user(self, id):
        await self.col.delete_many({"id": int(id)})

    # Admin list helpers (Owner locked)
    async def get_admins(self):
        doc = await self.col.find_one({"id": OWNER_ID}) or {}
        admins = doc.get("admins", [])
        return [int(x) for x in admins if str(x).isdigit() and int(x) != OWNER_ID]

    async def add_admin(self, admin_id: int):
        admin_id = int(admin_id)
        if admin_id == OWNER_ID:
            return False
        await self.col.update_one({"id": OWNER_ID}, {"$addToSet": {"admins": admin_id}}, upsert=True)
        return True

    async def remove_admin(self, admin_id: int):
        admin_id = int(admin_id)
        if admin_id == OWNER_ID:
            return False
        res = await self.col.update_one({"id": OWNER_ID}, {"$pull": {"admins": admin_id}})
        return res.modified_count > 0

    # Health, history, queue, logs, duplicates, backup/restore
    async def health_check(self):
        start = time.time()
        await self.client.admin.command("ping")
        latency_ms = round((time.time() - start) * 1000, 1)
        return {
            "ok": True,
            "latency_ms": latency_ms,
            "users": await self.col.count_documents({}),
            "history": await self.history_col.count_documents({}),
            "queue": await self.queue_col.count_documents({}),
            "logs": await self.logs_col.count_documents({}),
            "duplicates": await self.dups_col.count_documents({}),
        }

    async def add_history(self, item):
        doc = {"owner_id": OWNER_ID, "created_at": time.time(), **item}
        res = await self.history_col.insert_one(doc)
        return str(res.inserted_id)

    async def get_history(self, limit=20, query=None):
        flt = {"owner_id": OWNER_ID}
        if query:
            flt["$or"] = [
                {"source": {"$regex": query, "$options": "i"}},
                {"title": {"$regex": query, "$options": "i"}},
                {"status": {"$regex": query, "$options": "i"}},
            ]
        cursor = self.history_col.find(flt).sort("created_at", -1).limit(limit)
        return await cursor.to_list(length=limit)

    async def add_queue_item(self, source, kind="single", meta=None):
        doc = {
            "owner_id": OWNER_ID,
            "source": source,
            "kind": kind,
            "status": "pending",
            "meta": meta or {},
            "created_at": time.time(),
        }
        res = await self.queue_col.insert_one(doc)
        return str(res.inserted_id)

    async def get_queue(self, status=None, limit=30):
        flt = {"owner_id": OWNER_ID}
        if status:
            flt["status"] = status
        cursor = self.queue_col.find(flt).sort("created_at", 1).limit(limit)
        return await cursor.to_list(length=limit)

    async def clear_queue(self, status=None):
        flt = {"owner_id": OWNER_ID}
        if status:
            flt["status"] = status
        res = await self.queue_col.delete_many(flt)
        return res.deleted_count

    async def log_activity(self, level, action, detail=""):
        doc = {
            "owner_id": OWNER_ID,
            "level": level,
            "action": action,
            "detail": str(detail)[:1000],
            "created_at": time.time(),
        }
        await self.logs_col.insert_one(doc)

    async def get_logs(self, level=None, limit=25):
        flt = {"owner_id": OWNER_ID}
        if level:
            flt["level"] = level
        cursor = self.logs_col.find(flt).sort("created_at", -1).limit(limit)
        return await cursor.to_list(length=limit)

    async def is_duplicate(self, fingerprint):
        doc = await self.dups_col.find_one({"owner_id": OWNER_ID, "fingerprint": fingerprint})
        return doc is not None

    async def mark_duplicate(self, fingerprint, source=""):
        await self.dups_col.update_one(
            {"owner_id": OWNER_ID, "fingerprint": fingerprint},
            {"$set": {"source": source, "created_at": time.time()}},
            upsert=True
        )

    async def export_backup(self):
        return {
            "exported_at": time.time(),
            "owner_id": OWNER_ID,
            "users": await self.col.find({}, {"_id": 0}).to_list(length=None),
            "transfer_history": await self.history_col.find({}, {"_id": 0}).to_list(length=None),
            "transfer_queue": await self.queue_col.find({}, {"_id": 0}).to_list(length=None),
            "activity_logs": await self.logs_col.find({}, {"_id": 0}).to_list(length=None),
            "duplicates": await self.dups_col.find({}, {"_id": 0}).to_list(length=None),
        }

    async def restore_backup(self, data):
        if data.get("owner_id") != OWNER_ID:
            raise ValueError("Backup owner_id does not match locked OWNER_ID.")
        counts = {}
        mapping = [
            ("users", self.col),
            ("transfer_history", self.history_col),
            ("transfer_queue", self.queue_col),
            ("activity_logs", self.logs_col),
            ("duplicates", self.dups_col),
        ]
        for key, col in mapping:
            rows = data.get(key, [])
            if isinstance(rows, list) and rows:
                await col.delete_many({})
                await col.insert_many(rows)
            counts[key] = len(rows) if isinstance(rows, list) else 0
        return counts


db = Database(DB_URI)
