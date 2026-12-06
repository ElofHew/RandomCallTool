"""文件管理：目录访问、结果导出、样本库和 Base64 处理。"""
import os
import re
from base64 import b64decode, b64encode
from html import escape as html_escape
from time import strftime
from tkinter import messagebox
from core.logman import rctlog
from core.platutils import open_file_or_dir
from core.config import ConfigManager
from core.historyman import history_file_path
from core.info import rct_result_path, rct_desktop_result_path, rct_log_path, rct_appname, rct_rcplist_path, github, gitee, res_path, official_website, rct_version

# ── 名单读取限制 ──
MAX_FILE_BYTES = 8 * 1024 * 1024   # 源文件最多读取 8MB
MAX_NAMES = 1000                   # 单次最多读取 1000 个名字
MAX_NAME_LEN = 20                  # 单个名字最多 20 个字符

# 尝试解码源文件时的候选编码
TEXT_ENCODINGS = ("utf-8", "utf-8-sig", "gbk", "gb2312", "gb18030")


def normalize_name(name, limit=MAX_NAME_LEN):
    """去掉首尾空白，并把过长的名字截断到 limit 个字符

    limit 为 None 时不截断，仅去空白（用于检查名字是否超长）。
    """
    text = str(name).strip()
    if limit is None:
        return text
    return text[:limit] if len(text) > limit else text


# 名单分隔符：半角与全角（中文）逗号、分号及制表符
NAME_SEPARATORS = (",", "，", ";", "；", "、", "\t")


def read_text_file(path, max_bytes=MAX_FILE_BYTES):
    """读取文本文件（自动尝试多种编码），最多读取 max_bytes 字节

    Returns:
        (文本, 是否因超过 max_bytes 而被截断)
    """
    with open(path, "rb") as f:
        raw = f.read(max_bytes + 1)
    truncated = len(raw) > max_bytes
    if truncated:
        raw = raw[:max_bytes]

    # 先严格解码，保证按真实编码解析；截断切断多字节字符时再忽略残字节重试
    for errors in ("strict", "ignore"):
        for enc in TEXT_ENCODINGS:
            try:
                return raw.decode(enc, errors=errors), truncated
            except (UnicodeDecodeError, UnicodeError):
                continue
    # 官方要求首参为编码名，这里用候选列表首项占位
    raise UnicodeDecodeError(TEXT_ENCODINGS[0], raw, 0, len(raw),
                             "所有候选编码均无法解码")


def parse_names(text, limit=MAX_NAMES, name_limit=MAX_NAME_LEN):
    """把名单文本解析为名字列表

    按行切分，行内再按逗号 / 分号（含中文全角）/ 顿号 / 制表符切分；去空白与空项，
    名字统一截断到 MAX_NAME_LEN（name_limit=None 时不截断），最多返回 limit 个名字。
    """
    names = []
    # 一次切分：任一分隔符（半角/全角逗号、分号、顿号、制表符）都算分隔
    sep_pattern = "[" + re.escape("".join(NAME_SEPARATORS)) + "]"
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        for part in re.split(sep_pattern, line):
            name = normalize_name(part, name_limit)
            if not name:
                continue
            names.append(name)
            if len(names) >= limit:
                return names
    return names


class FileManager:
    """文件与目录相关的通用工具。"""    
    @staticmethod
    def get_result_path():
        """获取结果保存路径"""
        config = ConfigManager()
        if config.get("result_path", 0) == 1:
            save_dir = rct_desktop_result_path
        else:
            save_dir = rct_result_path
        
        if not os.path.exists(save_dir):
                os.makedirs(save_dir, exist_ok=True)
        
        return save_dir
    
    @staticmethod
    def open_directory(path):
        """打开目录"""
        try:
            if not os.path.exists(path):
                os.makedirs(path)
            open_file_or_dir(path)
            rctlog.info(f"打开目录: {path}")
            return True
        except Exception as e:
            rctlog.error(f"打开目录失败: {e}")
            messagebox.showerror("无法打开目录", f"打开目录时出错：\n{e}")
            return False
    
    @staticmethod
    def open_log_file():
        """打开今天的日志文件"""
        try:
            # 日志由 TimedRotatingFileHandler 按午夜滚动，当天文件为
            # {appname}.log，历史文件为 {appname}.log.{YYYY-MM-DD}
            log_file = os.path.join(rct_log_path, f"{rct_appname}.log")
            if os.path.exists(log_file):
                open_file_or_dir(log_file)
                rctlog.info("打开日志文件")
                return True
            else:
                messagebox.showinfo("暂无日志", "今天的日志文件不存在。")
                return False
        except Exception as e:
            rctlog.error(f"打开日志文件失败: {e}")
            messagebox.showerror("无法打开日志", f"打开日志文件时出错：\n{e}")
            return False

    @staticmethod
    def open_history_file():
        """打开今日历史记录文件"""
        try:
            path = history_file_path()
            if os.path.exists(path):
                open_file_or_dir(path)
                rctlog.info(f"打开历史记录文件: {path}")
                return True
            messagebox.showinfo("暂无记录", "今天的抽取历史记录文件不存在。")
            return False
        except Exception as e:
            rctlog.error(f"打开历史记录文件失败: {e}")
            messagebox.showerror("无法打开记录", f"打开历史记录文件时出错：\n{e}")
            return False


class SaveResult:
    """保存结果功能模块"""
    def __init__(self):
        self.config = ConfigManager()
    
    def make_html(self, class_name, result, save_message=None, timestamp=None):
        """生成HTML结果
        Args:
            timestamp: 可选，显示在HTML中的时间字符串
        """
        if class_name == "RandomGroup":
            cname = "随机抽组"
        elif class_name == "RandomPerson":
            cname = "随机抽人"
        else:
            cname = "抽取结果"

        result_text = "<br>".join(html_escape(str(item)) for item in result)
        current_time = timestamp or strftime('%Y-%m-%d %H:%M:%S')

        # 处理 tips 区域
        if save_message:
            tips_section = (
                '<div class="tips">\n'
                '            <p><strong>提示/说明</strong></p>\n'
                f'            <p style="font-size: 20px;">{html_escape(str(save_message))}</p>\n'
                "        </div>"
            )
        else:
            tips_section = ""

        # 从外置模板文件加载
        template_path = os.path.join(res_path, "htmltp.tpt")
        if os.path.isfile(template_path):
            with open(template_path, "r", encoding="utf-8") as f:
                raw = f.read()
        else:
            raw = "<html><body><h1>抽取结果 - {cname}</h1><p>{result_text}</p></body></html>"

        template = raw.format(
            cname=cname,
            current_time=current_time,
            result_text=result_text,
            result_count=len(result),
            tips_section=tips_section,
            version=rct_version,
            official=official_website,
            github=github,
            gitee=gitee,
        )
        return template
    
    def save_result(self, class_name, prefix, result, save_message="",
                    custom_timestamp=None, silent=False):
        """保存结果
        Args:
            custom_timestamp: 可选 "YYYY-MM-DD HH:MM:SS"，用于文件名和 HTML 内的抽取时间
            silent: True 时不弹出「保存成功」提示（由调用方自行提示）
        """
        if not result:
            rctlog.warning(f"[{prefix}] 结果为空，跳过保存")
            return None

        try:
            save_dir = FileManager.get_result_path()
            if custom_timestamp:
                ts_file = custom_timestamp.replace("-", "").replace(" ", "_").replace(":", "")
                ts_display = custom_timestamp
            else:
                ts_file = strftime("%Y%m%d_%H%M%S")
                ts_display = strftime("%Y-%m-%d %H:%M:%S")
            file_path = os.path.join(save_dir, f"{prefix}_{ts_file}.html")

            with open(file_path, 'w', encoding='utf-8') as file:
                file.write(self.make_html(class_name, result, save_message, ts_display))
            
            rctlog.info(f"[{prefix}] 结果已保存到: {file_path}")
            if not silent:
                messagebox.showinfo("保存成功", f"抽取结果已保存到：\n{file_path}")
            return file_path
            
        except Exception as e:
            rctlog.error(f"[{prefix}] 保存结果失败: {e}")
            messagebox.showerror("保存失败", f"保存结果时出错：\n{e}")
            return None

def base64decode(data=None, strict=False):
    """Base64 解码

    Args:
        strict: True 时解码失败会抛出 ValueError，而非静默返回空串
    """
    try:
        decoded = b64decode(data).decode('utf-8')
        rctlog.info("Base64解码成功")
        return decoded
    except Exception as e:
        rctlog.error(f"Base64解码失败: {e}")
        if strict:
            raise ValueError(f"Base64 解码失败：{e}") from e
        return ""


class SampleLibrary:
    """样本库管理器 — 管理 data/rcplist/ 下的 .rcp 样本文件"""

    _NAME_REGEX = re.compile(r'^[^\\/:*?"<>|]+$')

    @classmethod
    def ensure_dir(cls):
        os.makedirs(rct_rcplist_path, exist_ok=True)

    @classmethod
    def get_samples(cls):
        """返回 [(name, filepath), ...]，按修改时间降序"""
        cls.ensure_dir()
        items = []
        for f in os.listdir(rct_rcplist_path):
            if f.endswith(".rcp"):
                name = f[:-4]
                fp = os.path.join(rct_rcplist_path, f)
                mtime = os.path.getmtime(fp)
                items.append((name, fp, mtime))
        items.sort(key=lambda x: x[2], reverse=True)
        return [(n, p) for n, p, _ in items]

    @classmethod
    def validate_name(cls, name):
        """校验样本名是否合法，返回 (ok, 错误信息)"""
        if not name or not name.strip():
            return False, "样本名不能为空"
        if not cls._NAME_REGEX.match(name):
            return False, "样本名包含非法字符：\\ / : * ? \" < > |"
        if len(name) > 100:
            return False, "样本名过长（最多100字符）"
        return True, ""

    @classmethod
    def import_sample(cls, source_path, sample_name):
        """读取源文件 → 规范化名字 → 编码为 Base64 → 保存到 rcplist/{name}.rcp

        Returns:
            (目标路径, 提示信息列表)
        """
        cls.ensure_dir()
        ok, err = cls.validate_name(sample_name)
        if not ok:
            raise ValueError(err)

        dest = os.path.join(rct_rcplist_path, f"{sample_name}.rcp")

        # 已经是 .rcp 则不解码，直接复制（读取时会再按限制解析）
        if source_path.endswith(".rcp"):
            import shutil
            shutil.copy2(source_path, dest)
            rctlog.info(f"样本已复制导入: {source_path} -> {dest}")
            return dest, []

        content, truncated = read_text_file(source_path)
        names = parse_names(content)
        if not names:
            raise ValueError("文件中没有可用的名单数据")

        # 用不截断的解析结果判断是否真的发生了截断 / 超长，避免恰好等于上限时误报
        raw_name_parts = parse_names(content, limit=10 ** 9, name_limit=None)
        content_names = raw_name_parts

        notes = []
        if truncated:
            mb = MAX_FILE_BYTES // (1024 * 1024)
            notes.append(f"文件超过 {mb}MB，只读取了前 {mb}MB 内容。")
        if len(content_names) > MAX_NAMES:
            notes.append(f"名单过长，只读取了前 {MAX_NAMES} 个名字。")
        if any(len(n) > MAX_NAME_LEN for n in raw_name_parts):
            notes.append(f"超长名字已截断至 {MAX_NAME_LEN} 个字符。")

        # 编码为 Base64 保存
        raw = "\n".join(names).encode("utf-8")
        encoded = b64encode(raw).decode("utf-8")
        with open(dest, "w", encoding="utf-8") as f:
            f.write(encoded)
        if notes:
            rctlog.warning(f"样本已导入（含限制调整）: {source_path} -> {dest}; " + " ".join(notes))
        else:
            rctlog.info(f"样本已导入: {source_path} -> {dest}")
        return dest, notes

    @classmethod
    def export_rcp(cls, sample_name, dest_dir):
        """导出 .rcp 文件到指定目录，返回目标路径"""
        cls.ensure_dir()
        src = os.path.join(rct_rcplist_path, f"{sample_name}.rcp")
        if not os.path.exists(src):
            raise FileNotFoundError(f"样本 {sample_name} 不存在")
        import shutil
        dest = os.path.join(dest_dir, f"{sample_name}.rcp")
        shutil.copy2(src, dest)
        rctlog.info(f"样本已导出 (.rcp): {src} -> {dest}")
        return dest

    @classmethod
    def export_txt(cls, sample_name, dest_dir, encoding="utf-8"):
        """解码并导出为 .txt 文件到指定目录，返回目标路径"""
        cls.ensure_dir()
        src = os.path.join(rct_rcplist_path, f"{sample_name}.rcp")
        if not os.path.exists(src):
            raise FileNotFoundError(f"样本 {sample_name} 不存在")
        with open(src, "r", encoding="utf-8") as f:
            encoded = f.read()
        # 解码失败直接报错，避免写出空 TXT 却报告成功
        decoded = base64decode(encoded, strict=True)
        if not decoded:
            raise ValueError(f"样本 {sample_name} 内容为空，无法导出")
        dest = os.path.join(dest_dir, f"{sample_name}.txt")
        with open(dest, "w", encoding=encoding) as f:
            f.write(decoded)
        rctlog.info(f"样本已导出 (.txt): {src} -> {dest}")
        return dest

    @classmethod
    def delete_sample(cls, sample_name):
        """删除样本文件"""
        fp = os.path.join(rct_rcplist_path, f"{sample_name}.rcp")
        if os.path.exists(fp):
            os.remove(fp)
            rctlog.info(f"样本已删除: {fp}")
            return True
        return False

    @classmethod
    def rename_sample(cls, old_name, new_name):
        """重命名样本"""
        ok, err = cls.validate_name(new_name)
        if not ok:
            raise ValueError(err)
        old_fp = os.path.join(rct_rcplist_path, f"{old_name}.rcp")
        new_fp = os.path.join(rct_rcplist_path, f"{new_name}.rcp")
        if not os.path.exists(old_fp):
            raise FileNotFoundError(f"样本 {old_name} 不存在")
        if os.path.exists(new_fp):
            raise FileExistsError(f"样本名 {new_name} 已存在")
        os.rename(old_fp, new_fp)
        rctlog.info(f"样本已重命名: {old_name} -> {new_name}")

    @classmethod
    def load_names(cls, sample_name):
        """加载指定样本的名字列表（统一规范化，最多 1000 个）"""
        fp = os.path.join(rct_rcplist_path, f"{sample_name}.rcp")
        if not os.path.exists(fp):
            return []
        with open(fp, "r", encoding="utf-8") as f:
            encoded = f.read()
        return parse_names(base64decode(encoded))
