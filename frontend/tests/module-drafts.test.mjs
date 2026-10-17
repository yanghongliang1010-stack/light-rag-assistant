import assert from 'node:assert/strict';
import { test } from 'node:test';
import { initialConnectorPlan, mergeConnectorPlans } from '../src/state/import-workspace.js';
import { knowledgeOverlapPercent, normalizeKnowledgeChunking } from '../src/state/knowledge-chunking.js';

test('changing connector starts an independent plan with that system authorization choices', () => {
  const profile = { key: 'inventory_snapshot', display_name: '库存快照' };
  const system = name => ({ display_name: name, sync_modes: [{ key: `${name}-csv` }], auth_methods: [{ key: `${name}-read` }], schedules: [{ key: 'manual' }, { key: 'daily' }] });
  const first = initialConnectorPlan(system('ERP'), profile);
  first.resource_reference = 'ERP-warehouse';
  first.authorization_scope_ref = 'ERP-public-fixture';
  const second = initialConnectorPlan(system('CRM'), profile);
  assert.equal(second.connection_name, 'CRM · 库存快照');
  assert.equal(second.authorization_method, 'CRM-read');
  assert.equal(second.resource_reference, '');
  assert.equal(second.authorization_scope_ref, '');
  assert.equal(second.schedule_key, 'daily');
});

test('a late catalog response preserves a saved plan and refreshes existing plan state', () => {
  const current = [{ connector_draft_id: 'new', created_at: '2026-10-03T03:00:00Z' }, { connector_draft_id: 'old', connection_state: 'pending' }];
  const loaded = [{ connector_draft_id: 'old', connection_state: 'manual_export_ready' }];
  const merged = mergeConnectorPlans(current, loaded);
  assert.deepEqual(merged.map(plan => plan.connector_draft_id), ['new', 'old']);
  assert.equal(merged[1].connection_state, 'manual_export_ready');
  assert.equal(current[1].connection_state, 'pending');
});

test('chunk overlap follows the child retrieval fragment rather than the parent context', () => {
  assert.equal(knowledgeOverlapPercent({ parent_chunk_size: 800, child_chunk_size: 160, child_chunk_overlap: 24 }), 15);
  assert.equal(knowledgeOverlapPercent({ parent_chunk_size: 4000, child_chunk_size: 160, child_chunk_overlap: 24 }), 15);
});

test('chunk sizes enforce publisher boundaries and overlap stays shorter than the child', () => {
  assert.deepEqual(normalizeKnowledgeChunking({ parent_chunk_size: 20, child_chunk_size: 900, child_chunk_overlap: 999 }), { parent_chunk_size: 200, child_chunk_size: 200, child_chunk_overlap: 199 });
  assert.deepEqual(normalizeKnowledgeChunking({ parent_chunk_size: 9000, child_chunk_size: 10, child_chunk_overlap: -1 }), { parent_chunk_size: 4000, child_chunk_size: 80, child_chunk_overlap: 0 });
  assert.deepEqual(normalizeKnowledgeChunking({ parent_chunk_size: NaN, child_chunk_size: NaN, child_chunk_overlap: NaN }), { parent_chunk_size: 800, child_chunk_size: 160, child_chunk_overlap: 24 });
});
