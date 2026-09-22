#!/usr/bin/env node
/**
 * QA Core 模块说明：backend/scripts/backup_crypto.mjs
 * 模块职责：为 Pilot 备份流程提供受控的本地加密与解密辅助能力。
 * 主要流程：仅接收明确输入、密钥描述符与输出路径，完成一次性密码学转换。
 * 使用边界：不记录密钥、明文或私有备份内容；仅能由受控备份/恢复入口调用。
 */
// QA Core 私有备份的流式 AES-256-GCM 封装；密钥仅从继承文件描述符读取。

import { createCipheriv, createDecipheriv, randomBytes } from "node:crypto";
import { createReadStream, fstatSync, openSync, readSync, readFileSync } from "node:fs";
import { pipeline } from "node:stream/promises";

const MAGIC = Buffer.from("QCBK1");
const NONCE_BYTES = 12;
const TAG_BYTES = 16;

function option(name) {
  const index = process.argv.indexOf(name);
  return index === -1 ? null : process.argv[index + 1] ?? null;
}

function keyFromFileDescriptor() {
  const raw = readFileSync(Number(option("--key-fd"))).toString("utf8").trim();
  if (!/^[0-9a-f]{64}$/i.test(raw)) {
    throw new Error("INVALID_BACKUP_KEY");
  }
  return Buffer.from(raw, "hex");
}

async function encrypt() {
  const key = keyFromFileDescriptor();
  const nonce = randomBytes(NONCE_BYTES);
  const cipher = createCipheriv("aes-256-gcm", key, nonce);
  process.stdout.write(MAGIC);
  process.stdout.write(nonce);
  await pipeline(process.stdin, cipher, process.stdout, { end: false });
  process.stdout.write(cipher.getAuthTag());
}

async function decrypt() {
  const sourcePath = option("--input");
  if (!sourcePath) {
    throw new Error("ENCRYPTED_BACKUP_INPUT_REQUIRED");
  }
  const descriptor = openSync(sourcePath, "r");
  const byteSize = fstatSync(descriptor).size;
  if (byteSize < MAGIC.length + NONCE_BYTES + TAG_BYTES) {
    throw new Error("ENCRYPTED_BACKUP_TOO_SMALL");
  }
  const header = Buffer.alloc(MAGIC.length + NONCE_BYTES);
  readSync(descriptor, header, 0, header.length, 0);
  if (!header.subarray(0, MAGIC.length).equals(MAGIC)) {
    throw new Error("ENCRYPTED_BACKUP_FORMAT_INVALID");
  }
  const tag = Buffer.alloc(TAG_BYTES);
  readSync(descriptor, tag, 0, TAG_BYTES, byteSize - TAG_BYTES);
  const decipher = createDecipheriv("aes-256-gcm", keyFromFileDescriptor(), header.subarray(MAGIC.length));
  decipher.setAuthTag(tag);
  await pipeline(
    createReadStream(sourcePath, {
      start: header.length,
      end: byteSize - TAG_BYTES - 1,
    }),
    decipher,
    process.stdout,
    { end: false },
  );
}

const mode = process.argv[2];
if (mode === "encrypt") {
  await encrypt();
} else if (mode === "decrypt") {
  await decrypt();
} else {
  throw new Error("BACKUP_CRYPTO_MODE_REQUIRED");
}
