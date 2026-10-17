import assert from 'node:assert/strict';
import { test } from 'node:test';
import { inspectImportMetadata } from '../src/state/import-validation.js';
import { filterKnowledgeDocuments, inspectKnowledgeDraft, knowledgeDocumentPayloads, validKnowledgeAssetReference } from '../src/state/knowledge-publish.js';

const metadata = overrides => ({
  batch_type: 'DAILY_PARTITION_SNAPSHOT', source_system: 'public_fixture',
  source_export_id: 'fixture-20261005', authorization_scope_ref: 'public-local-use',
  business_date_start: '2026-10-05', business_date_end: '2026-10-05', ...overrides,
});
const document = overrides => ({
  id: 'doc-a', source_name: '公开合成规则', document_kind: 'POLICY', authorization_scope_ref: 'public-local-use',
  content_mode: 'text', text: '公开合成资料，仅用于本地测试。', content_blocks: [], ...overrides,
});
const inspect = (documents, overrides = {}) => inspectKnowledgeDraft({ versionKey: 'public-fixture-v1', documents, ...overrides });

test('snapshot metadata needs the same real calendar date in both fields', () => {
  assert.deepEqual(inspectImportMetadata(metadata()), []);
  for (const invalid of ['2026-02-30', '2026-13-01', '0000-01-01', 'bad']) {
    const issues = inspectImportMetadata(metadata({ business_date_start: invalid, business_date_end: invalid }));
    assert.equal(issues.filter(issue => issue.message === '填写有效业务日期。').length, 2);
  }
  assert.ok(inspectImportMetadata(metadata({ business_date_end: '2026-10-06' })).some(issue => issue.field === 'business_date_end'));
  assert.ok(inspectImportMetadata(metadata({ business_date_end: '' })).some(issue => issue.field === 'business_date_end'));
});

test('historical optional dates preserve admission scope and reject reversed ranges', () => {
  assert.deepEqual(inspectImportMetadata(metadata({ batch_type: 'HISTORICAL_FULL', business_date_start: '', business_date_end: '' })), []);
  assert.deepEqual(inspectImportMetadata(metadata({ batch_type: 'HISTORICAL_FULL', business_date_end: '' })), []);
  assert.deepEqual(inspectImportMetadata(metadata({ batch_type: 'HISTORICAL_FULL', business_date_start: '2024-02-29', business_date_end: '2026-10-05' })), []);
  assert.ok(inspectImportMetadata(metadata({ batch_type: 'HISTORICAL_FULL', business_date_start: '2026-10-06' })).some(issue => issue.field === 'business_date_end'));
});

test('metadata whitespace and over-limit identifiers never become ready', () => {
  const issues = inspectImportMetadata(metadata({ source_export_id: '  ', authorization_scope_ref: 'a'.repeat(129), source_system: 'b'.repeat(65) }));
  assert.deepEqual(issues.map(issue => issue.field), ['source_system', 'source_export_id', 'authorization_scope_ref']);
  assert.ok(inspectImportMetadata(metadata({ batch_type: 'UNKNOWN' })).some(issue => issue.field === 'batch_type'));
});

test('valid draft fields are counted separately from a missing or duplicate version', () => {
  assert.deepEqual(inspect([document()]), { issues: [], filledDocumentCount: 1 });
  const missing = inspect([document()], { versionKey: '' });
  assert.equal(missing.filledDocumentCount, 1);
  assert.deepEqual(missing.issues.map(issue => issue.field), ['version_key']);
  assert.equal(inspect([document()], { versions: [{ version_key: 'public-fixture-v1' }] }).issues[0].field, 'version_key');
  for (const key of ['Upper-case', 'bad key', '.bad', 'aa', 'a'.repeat(129)]) assert.equal(inspect([document()], { versionKey: key }).issues[0].field, 'version_key');
});

test('field errors carry stable document identities for hidden or reordered editors', () => {
  const incomplete = document({ id: 'doc-b', source_name: '短', authorization_scope_ref: '  ', text: '' });
  const result = inspect([document(), incomplete]);
  assert.equal(result.filledDocumentCount, 1);
  assert.deepEqual(result.issues.map(issue => [issue.documentId, issue.field]), [
    ['doc-b', 'source_name'], ['doc-b', 'authorization_scope_ref'], ['doc-b', 'text'],
  ]);
  assert.deepEqual(inspect([incomplete, document()]).issues.map(issue => issue.documentId), ['doc-b', 'doc-b', 'doc-b']);
});

test('duplicate trimmed names mark both documents incomplete rather than only the last', () => {
  const first = document();
  const second = document({ id: 'doc-b', source_name: ` ${first.source_name} ` });
  const result = inspect([first, second]);
  assert.equal(result.filledDocumentCount, 0);
  assert.deepEqual(new Set(result.issues.map(issue => issue.documentId)), new Set(['doc-a', 'doc-b']));
});

test('an inactive text or blocks draft neither fails validation nor leaks into the payload', () => {
  const draft = document({ content_blocks: [{ id: 'block-a', kind: 'image', title: '', text: '', asset_ref: '' }] });
  assert.equal(inspect([draft]).issues.length, 0);
  assert.deepEqual(knowledgeDocumentPayloads([draft])[0].content_blocks, []);
  draft.content_mode = 'blocks';
  assert.equal(inspect([draft]).filledDocumentCount, 0);
  draft.content_blocks[0].text = '授权图片的文字说明';
  draft.content_blocks[0].asset_ref = 'media:public-fixture';
  draft.text = '';
  assert.equal(inspect([draft]).issues.length, 0);
  assert.equal(knowledgeDocumentPayloads([draft])[0].text, '');
});

test('each block problem targets its own identity including optional retained asset metadata', () => {
  const draft = document({ content_mode: 'blocks', content_blocks: [
    { id: 'block-a', kind: 'text', title: '', text: '内容', asset_ref: '' },
    { id: 'block-b', kind: 'image', title: '', text: ' ', asset_ref: 'https://example.test/private.png' },
    { id: 'block-c', kind: 'table', title: '', text: '表格内容', asset_ref: 'file:private' },
  ] });
  const issues = inspect([draft]).issues;
  assert.deepEqual(issues.map(issue => [issue.blockId, issue.field]), [['block-b', 'text'], ['block-b', 'asset_ref'], ['block-c', 'asset_ref']]);
});

test('controlled asset identifiers allow Unicode names and reject paths, URLs and schemes', () => {
  for (const reference of ['media:public-v1', '素材:规则-1', 'file-id_1', '图片.说明']) assert.equal(validKnowledgeAssetReference(reference), true, reference);
  for (const reference of ['', '.', '..', 'a/b', 'a\\b', 'https://site.test/x', 'http:site', 'data:payload', 'File:private', 'a:b:c', 'a'.repeat(129)]) assert.equal(validKnowledgeAssetReference(reference), false, reference);
});

test('publish payload is trimmed, independent, and keeps block order without local UI fields', () => {
  const draft = document({ content_mode: 'blocks', text: 'unsent draft', source_name: '  公开合成规则  ', content_blocks: [
    { id: 'block-a', kind: 'table', title: '  时效表  ', text: ' 发货：1日 ', asset_ref: '' },
    { id: 'block-b', kind: 'image', title: ' ', text: ' 图片说明 ', asset_ref: ' media:fixture ' },
  ] });
  const payload = knowledgeDocumentPayloads([draft]);
  assert.equal(payload[0].source_name, '公开合成规则');
  assert.deepEqual(payload[0].content_blocks, [
    { kind: 'table', title: '时效表', text: '发货：1日', asset_ref: null },
    { kind: 'image', title: null, text: '图片说明', asset_ref: 'media:fixture' },
  ]);
  payload[0].content_blocks[0].text = 'different';
  assert.equal(draft.content_blocks[0].text, ' 发货：1日 ');
  assert.equal(draft.text, 'unsent draft');
});

test('document and block count limits and oversized file text are visible before server calls', () => {
  assert.ok(inspect([]).issues.some(issue => issue.field === 'documents'));
  assert.ok(inspect(Array.from({ length: 21 }, (_, index) => document({ id: `doc-${index}`, source_name: `资料名称-${index}` }))).issues.some(issue => issue.field === 'documents'));
  const emptyBlocks = document({ content_mode: 'blocks' });
  assert.equal(inspect([emptyBlocks]).issues[0].field, 'content_blocks');
  const blocks = Array.from({ length: 201 }, (_, index) => ({ id: `block-${index}`, kind: 'text', text: '内容', title: '', asset_ref: '' }));
  assert.ok(inspect([document({ content_mode: 'blocks', content_blocks: blocks })]).issues.some(issue => issue.field === 'content_blocks'));
  assert.ok(inspect([document({ text: 'a'.repeat(200001) })]).issues.some(issue => issue.field === 'text'));
});

test('directory search matches names and authorization while retaining original indices and references', () => {
  const drafts = [document(), document({ id: 'doc-b', source_name: '售后说明', authorization_scope_ref: 'SPECIAL-REF', text: '私密匹配词' })];
  const result = filterKnowledgeDocuments(drafts, ' special-ref ');
  assert.deepEqual(result.map(item => item.index), [1]);
  assert.equal(result[0].document, drafts[1]);
  assert.deepEqual(filterKnowledgeDocuments(drafts, '私密匹配词'), []);
  assert.equal(filterKnowledgeDocuments(drafts, '').length, 2);
});


test('knowledge field lengths match backend Unicode code points rather than UTF-16 units', () => {
  assert.ok(inspect([document({ source_name: '𠮷𠮷' })]).issues.some(issue => issue.field === 'source_name'));
  assert.equal(inspect([document({ source_name: '𠮷𠮷𠮷' })]).issues.length, 0);
  assert.equal(validKnowledgeAssetReference('𠮷'.repeat(128)), true);
  assert.equal(validKnowledgeAssetReference('𠮷'.repeat(129)), false);
  assert.equal(inspect([document({ text: '𠮷'.repeat(100001) })]).issues.length, 0);
});
