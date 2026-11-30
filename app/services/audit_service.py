import json


class AuditService:
    """Append-only audit trail for sensitive (admin) operations."""

    def __init__(self, db):
        self.db = db

    async def log(
        self,
        actor_id,
        action,
        entity_type=None,
        entity_id=None,
        details=None,
        connection=None,
    ):
        query = """
            INSERT INTO audit_log (
                actor_id, action, entity_type, entity_id, details
            )
            VALUES ($1, $2, $3, $4, $5::jsonb)
        """
        payload = json.dumps(details or {}, ensure_ascii=False, default=str)

        # When a connection is passed, the log joins the caller's transaction.
        if connection is not None:
            await connection.execute(
                query, actor_id, action, entity_type, entity_id, payload
            )
        else:
            await self.db.execute(
                query, actor_id, action, entity_type, entity_id, payload
            )