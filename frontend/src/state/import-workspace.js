/** Connector drafts stay scoped to the selected system; credentials are never part of a draft. */
export function initialConnectorPlan(connector, profile) {
  return {
    connection_name: `${connector.display_name} · ${profile.display_name}`,
    upload_profile_key: profile.key,
    sync_mode: connector.sync_modes[0]?.key || "manual_export_csv",
    authorization_method: connector.auth_methods[0]?.key || "",
    resource_reference: "",
    authorization_scope_ref: "",
    schedule_key: connector.schedules.find(item => item.key === "daily")?.key || connector.schedules[0]?.key || "",
  };
}

/** A list request begun before a save must not remove the newly saved plan. */
export function mergeConnectorPlans(current, loaded) {
  const byId = new Map(loaded.map(plan => [plan.connector_draft_id, plan]));
  for (const plan of current) if (!byId.has(plan.connector_draft_id)) byId.set(plan.connector_draft_id, plan);
  return [...byId.values()].sort((left, right) => (Date.parse(right.created_at) || 0) - (Date.parse(left.created_at) || 0));
}
