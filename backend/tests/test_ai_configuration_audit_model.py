from app.ai_platform.models import AIConfigurationAuditEvent


def test_ai_configuration_audit_event_is_append_only_scoped_and_indexed() -> None:
    table = AIConfigurationAuditEvent.__table__

    assert table.name == "ai_configuration_audit_events"
    assert {"organization_id", "actor_user_id", "action", "resource_type", "resource_id"} <= set(
        table.columns.keys()
    )
    assert {"before_snapshot", "after_snapshot", "changed_fields", "result", "request_id"} <= set(
        table.columns.keys()
    )

    foreign_keys = {foreign_key.parent.name: foreign_key for foreign_key in table.foreign_keys}
    assert foreign_keys["organization_id"].ondelete == "RESTRICT"
    assert foreign_keys["actor_user_id"].ondelete == "RESTRICT"

    indexes = {index.name: index for index in table.indexes}
    assert "ix_ai_configuration_audit_events_org_created" in indexes
    assert "ix_ai_configuration_audit_events_org_resource_created" in indexes
    assert "ix_ai_configuration_audit_events_org_actor_created" in indexes

    constraints = {constraint.name: constraint for constraint in table.constraints}
    assert "ck_ai_configuration_audit_events_resource_type" in constraints
    assert "ck_ai_configuration_audit_events_action" in constraints
    assert "ck_ai_configuration_audit_events_result" in constraints
    assert (
        str(constraints["ck_ai_configuration_audit_events_result"].sqltext) == "result = 'success'"
    )
    assert "ck_ai_configuration_audit_events_changed_fields_array" in constraints
