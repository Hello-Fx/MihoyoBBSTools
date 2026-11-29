"""签到失败邮件通知

SMTP 配置全部来自环境变量（GitHub Actions Secrets），未配置时自动跳过。
发信过程中的任何异常都只记录日志，不会影响签到主流程。
"""
import os
import re
import smtplib
import ssl
from datetime import datetime
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr
from typing import Iterable, List, Sequence, Tuple, Union

from loghelper import log

# 默认使用 SSL 端口，非 SSL（STARTTLS）请自行设置 MAIL_PORT 与 MAIL_SSL=false
DEFAULT_PORT = 465
SMTP_TIMEOUT = 30


def _env(name: str, default: str = "") -> str:
    """读取环境变量，去除首尾空白"""
    return str(os.getenv(name) or default).strip()


def is_enabled() -> bool:
    """是否已配置失败邮件通知（MAIL_HOST 与 MAIL_TO 同时存在才启用）"""
    return bool(_env("MAIL_HOST") and _env("MAIL_TO"))


def get_recipients() -> List[str]:
    """解析收件人列表，支持逗号、分号或空白分隔"""
    return [addr for addr in re.split(r"[,;\s]+", _env("MAIL_TO")) if addr]


def _get_port() -> int:
    try:
        return int(_env("MAIL_PORT", str(DEFAULT_PORT)))
    except ValueError:
        log.warning(f"MAIL_PORT 配置无效，使用默认端口 {DEFAULT_PORT}")
        return DEFAULT_PORT


def _use_ssl() -> bool:
    return _env("MAIL_SSL", "true").lower() not in ("0", "false", "no", "off")


def send_mail(subject: str, body: str) -> bool:
    """发送纯文本邮件，成功返回 True，失败仅记录日志"""
    if not is_enabled():
        return False

    host = _env("MAIL_HOST")
    port = _get_port()
    user = _env("MAIL_USER")
    password = _env("MAIL_PASS")
    sender = _env("MAIL_FROM") or user
    recipients = get_recipients()
    if not sender:
        log.warning("失败邮件通知未发送：请配置 MAIL_FROM 或 MAIL_USER")
        return False

    server = None
    try:
        message = MIMEText(body, "plain", "utf-8")
        message["Subject"] = Header(subject, "utf-8")
        message["From"] = formataddr(("MihoyoBBSTools", sender))
        message["To"] = ", ".join(recipients)
        if _use_ssl():
            server = smtplib.SMTP_SSL(host, port, timeout=SMTP_TIMEOUT, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(host, port, timeout=SMTP_TIMEOUT)
            server.ehlo()
            if server.has_extn("starttls"):
                server.starttls(context=ssl.create_default_context())
                server.ehlo()
        if user and password:
            server.login(user, password)
        server.sendmail(sender, recipients, message.as_string())
    except Exception as e:
        log.warning(f"失败邮件通知发送失败：{e}")
        return False
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass
    log.info(f"签到失败邮件已发送至：{', '.join(recipients)}")
    return True


def send_failure_notice(failures: Sequence[Tuple[str, Union[str, Iterable[str]]]]) -> bool:
    """把所有失败账号汇总成一封邮件发送

    :param failures: [(账号名, 失败原因或失败原因列表)]
    :return: 是否发送成功
    """
    if not failures:
        return False
    if not is_enabled():
        log.info("未配置失败邮件通知（MAIL_HOST/MAIL_TO），跳过发送")
        return False

    lines = [f"共 {len(failures)} 个账号签到失败：", ""]
    for name, reasons in failures:
        lines.append(f"【{name}】")
        reason_list = [reasons] if isinstance(reasons, str) else list(reasons)
        for reason in reason_list:
            for line in str(reason).splitlines():
                if line.strip():
                    lines.append(f"  - {line.strip()}")
        lines.append("")
    lines.append(f"发送时间：{datetime.now():%Y-%m-%d %H:%M:%S}")

    subject = f"「米游社签到」{len(failures)} 个账号签到失败"
    return send_mail(subject, "\n".join(lines))
