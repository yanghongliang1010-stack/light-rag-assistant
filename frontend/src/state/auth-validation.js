/**
 * 登录和注册表单使用的前端校验规则。
 * 服务端仍会重复校验；此模块负责在页面提交前阻止无效表单。
 */

const LOGIN_NAME = /^[a-z][a-z0-9_.-]{2,63}$/;
const EMAIL = /^[a-z0-9.!#$%&'*+/=?^_|{}~-]+@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/i;

export function validateLogin({ loginName, password }) {
  const errors = {};
  const normalizedName = String(loginName || "").trim().toLowerCase();
  if (!LOGIN_NAME.test(normalizedName)) errors.loginName = "用户名为 3–64 位小写字母开头，可含数字、点、下划线和连字符。";
  if (String(password || "").length < 12 || String(password || "").length > 256) {
    errors.password = "密码长度需要为 12–256 个字符。";
  }
  return errors;
}

export function validateRegistrationBasics({ loginName, email, password, passwordConfirmation }) {
  const errors = {};
  const normalizedName = String(loginName || "").trim().toLowerCase();
  const normalizedEmail = String(email || "").trim().toLowerCase();
  if (!LOGIN_NAME.test(normalizedName)) errors.loginName = "用户名为 3–64 位小写字母开头，可含数字、点、下划线和连字符。";
  if (normalizedEmail.length > 320 || !EMAIL.test(normalizedEmail)) errors.email = "请输入有效的邮箱地址。";
  if (String(password || "").length < 12 || String(password || "").length > 256) {
    errors.password = "密码长度需要为 12–256 个字符。";
  }
  if (String(passwordConfirmation || "").length < 12 || passwordConfirmation !== password) {
    errors.passwordConfirmation = "两次输入的密码不一致。";
  }
  return errors;
}

export function validateRegistration({ loginName, email, password, passwordConfirmation, code, termsAccepted }) {
  const errors = validateRegistrationBasics({ loginName, email, password, passwordConfirmation });
  if (!/^[0-9]{6}$/.test(String(code || ""))) errors.code = "请输入邮件中的 6 位数字验证码。";
  if (!termsAccepted) errors.termsAccepted = "请先阅读并同意服务条款与隐私说明。";
  return errors;
}

/** 当前账号密码注册：复用登录字段规则，不要求邮箱／验证码。 */
export function validateAccountRegistration({ loginName, password, passwordConfirmation, termsAccepted }) {
  const errors = validateLogin({ loginName, password });
  if (errors.loginName) errors.loginName = '3–64位，小写字母开头，可用数字、._-';
  if (errors.password) errors.password = '密码需为12–256个字符。';
  if (passwordConfirmation !== password || String(passwordConfirmation || '').length < 12) errors.passwordConfirmation = '两次输入的密码不一致。';
  if (!termsAccepted) errors.termsAccepted = '请先阅读并同意服务条款与隐私说明。';
  return errors;
}
