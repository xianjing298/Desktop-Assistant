# -*- coding: utf-8 -*-
"""界面多语言（中文 / English / Français / 日本語）。

只覆盖固定界面文案。分类名同时是「桌面整理」下的真实文件夹名，所以
目录名永远保持中文，界面显示按语言做映射；用户自建分类原样显示。
非中文语言不显示农历，只显示公历日期。
"""

from __future__ import annotations

import datetime

# (语言代码, 选项上显示的名字)
LANGUAGES: tuple[tuple[str, str], ...] = (
    ("zh", "中文"),
    ("en", "English"),
    ("fr", "Français"),
    ("ja", "日本語"),
)
LANGUAGE_CODES: tuple[str, ...] = tuple(code for code, _label in LANGUAGES)
DEFAULT_LANGUAGE = "zh"


def normalize_language(value: object) -> str:
    """把任意输入规范成受支持的语言代码，非法值回退中文。"""
    code = str(value or "").strip().lower()
    return code if code in LANGUAGE_CODES else DEFAULT_LANGUAGE


def language_label(code: str) -> str:
    """返回语言选项的显示名。"""
    for item_code, label in LANGUAGES:
        if item_code == code:
            return label
    return LANGUAGES[0][1]


def shows_lunar(code: str) -> bool:
    """是否展示农历（仅中文界面展示）。"""
    return normalize_language(code) == "zh"


STRINGS: dict[str, dict[str, str]] = {
    "app_title": {
        "zh": "先净桌面助手", "en": "Desktop Assistant",
        "fr": "Assistant de bureau", "ja": "デスクトップアシスタント",
    },
    "organize": {"zh": "整理桌面", "en": "Organize", "fr": "Ranger", "ja": "整理する"},
    "restore": {"zh": "还原桌面", "en": "Restore", "fr": "Restaurer", "ja": "元に戻す"},
    "calculator": {"zh": "计算器", "en": "Calculator", "fr": "Calculatrice", "ja": "電卓"},
    "settings": {"zh": "设置", "en": "Settings", "fr": "Paramètres", "ja": "設定"},
    "icon_size": {
        "zh": "图标大小", "en": "Icon size", "fr": "Taille des icônes", "ja": "アイコンサイズ",
    },
    "language": {"zh": "语言", "en": "Language", "fr": "Langue", "ja": "言語"},
    "reset_window": {
        "zh": "恢复默认窗口尺寸", "en": "Reset window size",
        "fr": "Taille de fenêtre par défaut", "ja": "ウィンドウサイズを初期化",
    },
    "public_label": {
        "zh": "整理公共桌面图标", "en": "Include public desktop",
        "fr": "Inclure le bureau public", "ja": "共有デスクトップを含める",
    },
    "on": {"zh": "已开", "en": "On", "fr": "Activé", "ja": "オン"},
    "off": {"zh": "已关", "en": "Off", "fr": "Désactivé", "ja": "オフ"},
    "public_hint_admin": {
        "zh": "移动公共桌面图标需要管理员权限",
        "en": "Moving public desktop items needs admin rights",
        "fr": "Déplacer ces éléments exige des droits administrateur",
        "ja": "共有デスクトップの移動には管理者権限が必要です",
    },
    "public_status_on_admin": {
        "zh": "已开启：整理时一并收纳公共桌面",
        "en": "On: items shared by all users are included",
        "fr": "Activé : le bureau public est inclus",
        "ja": "オン：共有デスクトップも整理します",
    },
    "public_status_on_noadmin": {
        "zh": "未以管理员身份运行，公共桌面图标将被跳过",
        "en": "Not running as admin — public items will be skipped",
        "fr": "Sans droits administrateur — éléments publics ignorés",
        "ja": "管理者として実行していないため共有項目はスキップされます",
    },
    "public_status_off": {
        "zh": "开启后会把所有用户共用的桌面图标一并整理",
        "en": "When on, icons shared by all users are organized too",
        "fr": "Activé, les icônes partagées par tous sont incluses",
        "ja": "オンにすると全ユーザー共有のアイコンも整理します",
    },
    "uninstall": {"zh": "卸载本软件", "en": "Uninstall", "fr": "Désinstaller", "ja": "アンインストール"},
    "uninstall_hint": {
        "zh": "卸载不会删除桌面文件与整理记录",
        "en": "Uninstall keeps your desktop files and records",
        "fr": "La désinstallation conserve vos fichiers et l'historique",
        "ja": "アンインストールしてもファイルと記録は残ります",
    },
    "today": {"zh": "今天", "en": "Today", "fr": "Aujourd'hui", "ja": "今日"},
    "empty_items": {"zh": "暂无文件", "en": "No items", "fr": "Aucun élément", "ja": "ファイルなし"},
    "items": {"zh": "{n} 项", "en": "{n} items", "fr": "{n} éléments", "ja": "{n} 項目"},
    "drop_hint": {
        "zh": "松手放入「{cat}」", "en": "Drop into “{cat}”",
        "fr": "Déposer dans « {cat} »", "ja": "「{cat}」にドロップ",
    },
    "organized": {
        "zh": "已整理 {n} 项", "en": "Organized {n} items",
        "fr": "{n} éléments rangés", "ja": "{n} 件整理しました",
    },
    "already_clean": {
        "zh": "桌面已整理", "en": "Desktop is already tidy",
        "fr": "Bureau déjà rangé", "ja": "すでに整理済みです",
    },
    "restored": {
        "zh": "已还原 {n} 项", "en": "Restored {n} items",
        "fr": "{n} éléments restaurés", "ja": "{n} 件戻しました",
    },
    "nothing_to_restore": {
        "zh": "无需还原", "en": "Nothing to restore",
        "fr": "Rien à restaurer", "ja": "戻す項目はありません",
    },
    "skipped_suffix": {
        "zh": "，跳过 {n} 项", "en": ", {n} skipped",
        "fr": ", {n} ignoré(s)", "ja": "、{n} 件スキップ",
    },
    "max_categories": {
        "zh": "最多 {n} 个分类", "en": "At most {n} categories",
        "fr": "Maximum {n} catégories", "ja": "カテゴリは最大 {n} 個",
    },
    "min_categories": {
        "zh": "至少保留 {n} 个分类", "en": "Keep at least {n} categories",
        "fr": "Gardez au moins {n} catégories", "ja": "最低 {n} 個のカテゴリが必要",
    },
    "add_category": {
        "zh": "新建分类…", "en": "New category…",
        "fr": "Nouvelle catégorie…", "ja": "カテゴリを追加…",
    },
    "delete_category": {
        "zh": "删除分类「{cat}」", "en": "Delete “{cat}”",
        "fr": "Supprimer « {cat} »", "ja": "「{cat}」を削除",
    },
    "new_category_title": {
        "zh": "新建分类", "en": "New category",
        "fr": "Nouvelle catégorie", "ja": "カテゴリを追加",
    },
    "new_category_prompt": {
        "zh": "请输入分类名称（最多 6 个字）",
        "en": "Enter a category name (max 6 chars)",
        "fr": "Nom de la catégorie (6 caractères max)",
        "ja": "カテゴリ名を入力（6文字まで）",
    },
    "category_added": {
        "zh": "已新增分类「{cat}」", "en": "Added “{cat}”",
        "fr": "« {cat} » ajoutée", "ja": "「{cat}」を追加しました",
    },
    "category_invalid": {
        "zh": "分类名称不合法", "en": "Invalid category name",
        "fr": "Nom de catégorie invalide", "ja": "カテゴリ名が正しくありません",
    },
    "delete_confirm": {
        "zh": "删除分类卡片「{cat}」？\n\n其中的文件会全部移回桌面，不会被删除。",
        "en": "Delete the “{cat}” card?\n\nAll items inside will be moved back to the desktop (nothing is deleted).",
        "fr": "Supprimer la carte « {cat} » ?\n\nTous ses éléments seront remis sur le bureau (aucune suppression).",
        "ja": "「{cat}」カードを削除しますか？\n\n中の項目はすべてデスクトップに戻します（削除はしません）。",
    },
    "delete_failed": {
        "zh": "删除失败，请查看日志", "en": "Delete failed — see the log",
        "fr": "Échec de la suppression — voir le journal", "ja": "削除に失敗しました（ログ参照）",
    },
    "delete_partial": {
        "zh": "{n} 项未能移回桌面，分类已保留",
        "en": "{n} items could not be moved back; category kept",
        "fr": "{n} éléments non déplacés ; catégorie conservée",
        "ja": "{n} 件を戻せませんでした（カテゴリは保持）",
    },
    "deleted": {"zh": "已删除「{cat}」", "en": "Deleted “{cat}”", "fr": "« {cat} » supprimée", "ja": "「{cat}」を削除しました"},
    "deleted_moved_suffix": {
        "zh": "，{n} 项已移回桌面", "en": ", {n} items moved back",
        "fr": ", {n} éléments remis sur le bureau", "ja": "、{n} 件をデスクトップに戻しました",
    },
    "op_failed_retry": {
        "zh": "操作失败，请重试", "en": "Operation failed — please retry",
        "fr": "Échec de l'opération — réessayez", "ja": "操作に失敗しました。もう一度お試しください",
    },
    "op_failed_log": {
        "zh": "操作失败，请查看日志", "en": "Operation failed — see the log",
        "fr": "Échec de l'opération — voir le journal", "ja": "操作に失敗しました（ログ参照）",
    },
    "icon_size_updated": {
        "zh": "图标大小已更新", "en": "Icon size updated",
        "fr": "Taille des icônes mise à jour", "ja": "アイコンサイズを更新しました",
    },
    "window_size_reset": {
        "zh": "已恢复默认窗口尺寸", "en": "Window size reset",
        "fr": "Taille de fenêtre réinitialisée", "ja": "ウィンドウサイズを初期化しました",
    },
    "public_disabled_notice": {
        "zh": "已关闭公共桌面整理", "en": "Public desktop turned off",
        "fr": "Bureau public désactivé", "ja": "共有デスクトップをオフにしました",
    },
    "public_enabled_notice": {
        "zh": "已开启公共桌面整理", "en": "Public desktop turned on",
        "fr": "Bureau public activé", "ja": "共有デスクトップをオンにしました",
    },
    "public_enabled_noadmin_notice": {
        "zh": "已开启，但需以管理员身份运行才会生效",
        "en": "On, but it only takes effect when running as admin",
        "fr": "Activé, mais effectif seulement en administrateur",
        "ja": "オンにしましたが、管理者として実行した場合のみ有効です",
    },
    "drop_failed": {
        "zh": "拖入失败，请查看日志", "en": "Drop failed — see the log",
        "fr": "Échec du dépôt — voir le journal", "ja": "ドロップに失敗しました（ログ参照）",
    },
    "drop_done": {
        "zh": "已放入「{cat}」{n} 项{suffix}", "en": "Moved {n} items into “{cat}”{suffix}",
        "fr": "{n} éléments placés dans « {cat} »{suffix}", "ja": "「{cat}」に {n} 件入れました{suffix}",
    },
    "drop_failed_count": {
        "zh": "拖入失败 {n} 项，请查看日志", "en": "{n} items failed — see the log",
        "fr": "{n} éléments en échec — voir le journal", "ja": "{n} 件失敗しました（ログ参照）",
    },
    "already_in_category": {
        "zh": "该文件已在对应分类中", "en": "This file is already in that category",
        "fr": "Ce fichier est déjà dans cette catégorie", "ja": "このファイルは既に分類内にあります",
    },
    "drag_out_done": {
        "zh": "已从分类移出：{name}", "en": "Moved out: {name}",
        "fr": "Retiré de la catégorie : {name}", "ja": "分類から移動しました：{name}",
    },
    "menu_send_back": {
        "zh": "发送回桌面", "en": "Send back to desktop",
        "fr": "Renvoyer sur le bureau", "ja": "デスクトップに戻す",
    },
    "restored_one": {
        "zh": "已发送回桌面：{name}", "en": "Sent back: {name}",
        "fr": "Renvoyé sur le bureau : {name}", "ja": "デスクトップに戻しました：{name}",
    },
    "menu_open": {
        "zh": "打开", "en": "Open", "fr": "Ouvrir", "ja": "開く",
    },
    "menu_delete": {
        "zh": "删除（移到回收站）", "en": "Delete (to Recycle Bin)",
        "fr": "Supprimer (vers la corbeille)", "ja": "削除（ごみ箱へ）",
    },
    "menu_shell": {
        "zh": "更多操作（系统菜单）…", "en": "More options (system menu)…",
        "fr": "Plus d'options (menu système)…", "ja": "その他の操作（システムメニュー）…",
    },
    "deleted_one": {
        "zh": "已删除到回收站：{name}", "en": "Moved to Recycle Bin: {name}",
        "fr": "Envoyé à la corbeille : {name}", "ja": "ごみ箱に移動しました：{name}",
    },
    "delete_failed": {
        "zh": "删除失败，文件可能被占用，详见日志",
        "en": "Delete failed — the file may be in use; see the log",
        "fr": "Échec de la suppression — fichier peut-être utilisé ; voir le journal",
        "ja": "削除できませんでした（使用中の可能性）。ログを確認してください",
    },
    "update_check": {
        "zh": "检查更新", "en": "Check for updates",
        "fr": "Vérifier les mises à jour", "ja": "更新を確認",
    },
    "update_checking": {
        "zh": "正在检查更新…", "en": "Checking for updates…",
        "fr": "Recherche de mises à jour…", "ja": "更新を確認しています…",
    },
    "update_latest": {
        "zh": "已是最新版本 v{v}", "en": "You're up to date (v{v})",
        "fr": "Vous avez la dernière version (v{v})", "ja": "最新バージョンです（v{v}）",
    },
    "update_available": {
        "zh": "发现新版本 v{v}，正在下载…", "en": "Found v{v}, downloading…",
        "fr": "Nouvelle version v{v} trouvée, téléchargement…",
        "ja": "新バージョン v{v} を検出、ダウンロード中…",
    },
    "update_downloading": {
        "zh": "正在下载安装包 {pct}%", "en": "Downloading installer {pct}%",
        "fr": "Téléchargement de l'installateur {pct}%",
        "ja": "インストーラーをダウンロード中 {pct}%",
    },
    "update_failed": {
        "zh": "检查更新失败，请检查网络后重试",
        "en": "Update check failed — check your network and retry",
        "fr": "Échec de la vérification — vérifiez le réseau",
        "ja": "更新の確認に失敗しました。ネットワークを確認してください",
    },
    "update_download_failed": {
        "zh": "安装包下载失败，请稍后重试",
        "en": "Installer download failed — try again later",
        "fr": "Téléchargement de l'installateur échoué",
        "ja": "インストーラーのダウンロードに失敗しました",
    },
    "update_no_asset": {
        "zh": "新版本没有安装包，请到发布页手动下载",
        "en": "No installer in that release — download it manually",
        "fr": "Aucun installateur dans cette version — téléchargez-le manuellement",
        "ja": "このバージョンにインストーラーがありません。手動でダウンロードしてください",
    },
    "update_portable": {
        "zh": "当前是免安装（U 盘）版本，请到发布页手动下载最新版",
        "en": "Portable copy — download the latest version manually",
        "fr": "Version portable — téléchargez la dernière version manuellement",
        "ja": "ポータブル版です。最新版を手動でダウンロードしてください",
    },
    "update_installing": {
        "zh": "正在安装新版本，程序即将重启…", "en": "Installing, the app will restart…",
        "fr": "Installation en cours, redémarrage…", "ja": "インストール中。まもなく再起動します…",
    },
    "lang_updated": {
        "zh": "语言已切换", "en": "Language updated",
        "fr": "Langue modifiée", "ja": "言語を変更しました",
    },
    "uninstall_not_installed": {
        "zh": "当前为免安装（U 盘）运行，未找到卸载程序。\n\n是否打开 Windows「设置 - 应用」手动卸载？\n也可以先退出本程序，再直接删除安装目录。",
        "en": "This is a portable (USB) copy, so no uninstaller was found.\n\nOpen Windows “Settings - Apps” to uninstall manually?\nYou can also quit the app and delete its folder.",
        "fr": "Version portable (clé USB) : aucun désinstalleur trouvé.\n\nOuvrir « Paramètres - Applications » pour désinstaller manuellement ?\nVous pouvez aussi quitter l'application et supprimer son dossier.",
        "ja": "ポータブル（USB）版のためアンインストーラが見つかりません。\n\nWindows の「設定 - アプリ」を開いて手動で削除しますか？\nアプリを終了してフォルダーを削除する方法もあります。",
    },
    "uninstall_organized": {
        "zh": "桌面文件目前仍处于整理状态。\n\n「是」先还原桌面再卸载；\n「否」直接卸载（文件保留在「桌面整理」文件夹）；\n「取消」暂不卸载。",
        "en": "Desktop items are still organized.\n\nYes: restore the desktop first, then uninstall;\nNo: uninstall directly (files stay in “Desktop Organizer”);\nCancel: do nothing.",
        "fr": "Le bureau est encore rangé.\n\nOui : restaurer puis désinstaller ;\nNon : désinstaller directement (fichiers conservés) ;\nAnnuler : ne rien faire.",
        "ja": "デスクトップは整理されたままです。\n\n「はい」先に戻してからアンインストール\n「いいえ」そのままアンインストール（ファイルは保持）\n「キャンセル」何もしない",
    },
    "uninstall_confirm": {
        "zh": "确定要卸载「{app}」吗？\n\n· 程序本体与安装目录将被移除\n· 桌面文件与「桌面整理」目录不会被删除\n· 设置与整理记录保留在 {dir}",
        "en": "Uninstall “{app}”?\n\n· The program and its install folder will be removed\n· Desktop files and the category folder are kept\n· Settings and records stay in {dir}",
        "fr": "Désinstaller « {app} » ?\n\n· Le programme et son dossier seront supprimés\n· Les fichiers du bureau et le dossier de classement sont conservés\n· Paramètres et historique restent dans {dir}",
        "ja": "「{app}」をアンインストールしますか？\n\n· プログラムとインストール先を削除します\n· デスクトップのファイルと整理フォルダーは残ります\n· 設定と記録は {dir} に残ります",
    },
    "uninstall_launch_failed": {
        "zh": "无法启动卸载程序，请到系统「应用」中卸载",
        "en": "Could not start the uninstaller — use Windows “Apps” instead",
        "fr": "Impossible de lancer le désinstalleur — utilisez « Applications »",
        "ja": "アンインストーラーを起動できません。「アプリ」から削除してください",
    },
    "startup": {
        "zh": "开机启动", "en": "Start with Windows",
        "fr": "Lancer au démarrage", "ja": "スタートアップに登録",
    },
    "startup_on_notice": {
        "zh": "已开启开机启动", "en": "Will start with Windows",
        "fr": "Démarrage automatique activé", "ja": "スタートアップに登録しました",
    },
    "startup_off_notice": {
        "zh": "已关闭开机启动", "en": "Startup entry removed",
        "fr": "Démarrage automatique désactivé", "ja": "スタートアップから削除しました",
    },
    "startup_failed_notice": {
        "zh": "设置开机启动失败", "en": "Could not change startup setting",
        "fr": "Impossible de modifier le démarrage", "ja": "スタートアップ設定を変更できません",
    },
    "icon_small": {"zh": "小", "en": "S", "fr": "P", "ja": "小"},
    "icon_medium": {"zh": "中", "en": "M", "fr": "M", "ja": "中"},
    "icon_large": {"zh": "大", "en": "L", "fr": "G", "ja": "大"},
    "icon_xlarge": {"zh": "特大", "en": "XL", "fr": "XL", "ja": "特大"},
}

# 内置分类的中文名 → 各语言显示名（目录名始终是中文）
CATEGORY_LABELS: dict[str, dict[str, str]] = {
    "程序": {"en": "Apps", "fr": "Applis", "ja": "アプリ"},
    "图片": {"en": "Images", "fr": "Images", "ja": "画像"},
    "文档": {"en": "Docs", "fr": "Docs", "ja": "書類"},
    "压缩": {"en": "Zips", "fr": "Zips", "ja": "圧縮"},
    "目录": {"en": "Folders", "fr": "Dossiers", "ja": "フォルダ"},
    "其它": {"en": "Others", "fr": "Autres", "ja": "その他"},
}

MONTH_NAMES = {
    "en": ("January", "February", "March", "April", "May", "June",
           "July", "August", "September", "October", "November", "December"),
    "fr": ("janvier", "février", "mars", "avril", "mai", "juin",
           "juillet", "août", "septembre", "octobre", "novembre", "décembre"),
}

WEEKDAYS = {
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
    "fr": ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"),
    "ja": ("月曜日", "火曜日", "水曜日", "木曜日", "金曜日", "土曜日", "日曜日"),
}

WEEKDAY_HEADERS = {
    "zh": ("一", "二", "三", "四", "五", "六", "日"),
    "en": ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"),
    "fr": ("Lu", "Ma", "Me", "Je", "Ve", "Sa", "Di"),
    "ja": ("月", "火", "水", "木", "金", "土", "日"),
}


def tr(key: str, lang: str, **kwargs: object) -> str:
    """按语言取文案，并用 kwargs 做格式化；缺失时回退中文再回退键名。"""
    code = normalize_language(lang)
    table = STRINGS.get(key, {})
    text = table.get(code) or table.get(DEFAULT_LANGUAGE) or key
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return text
    return text


def display_category(name: str, lang: str) -> str:
    """分类标签的显示名：内置分类按语言映射，自建分类原样返回。"""
    code = normalize_language(lang)
    if code == DEFAULT_LANGUAGE:
        return name
    return CATEGORY_LABELS.get(name, {}).get(code, name)


def weekday_header(lang: str) -> tuple[str, ...]:
    """日历表头的星期缩写。"""
    return WEEKDAY_HEADERS.get(normalize_language(lang), WEEKDAY_HEADERS["zh"])


def date_line(date: datetime.date, lang: str, lunar_text: str = "") -> str:
    """顶栏日期行：中文用农历串，其余语言只显示公历。"""
    code = normalize_language(lang)
    if code == "zh":
        return lunar_text or f"{date.year}年{date.month}月{date.day}日"
    if code == "ja":
        return f"{date.year}年{date.month}月{date.day}日 {WEEKDAYS['ja'][date.weekday()]}"
    if code == "fr":
        return f"{date.day} {MONTH_NAMES['fr'][date.month - 1]} {date.year} · {WEEKDAYS['fr'][date.weekday()]}"
    return f"{MONTH_NAMES['en'][date.month - 1]} {date.day}, {date.year} · {WEEKDAYS['en'][date.weekday()]}"


def calendar_header(year: int, month: int, lang: str, lunar_text: str = "") -> str:
    """日历标题：中文带干支生肖，其它语言用本地化的「月 + 年」。"""
    code = normalize_language(lang)
    if code == "zh":
        return lunar_text or f"{year}年{month}月"
    if code == "ja":
        return f"{year}年{month}月"
    return f"{MONTH_NAMES[code][month - 1]} {year}"


__all__ = [
    "LANGUAGES", "LANGUAGE_CODES", "DEFAULT_LANGUAGE", "STRINGS", "CATEGORY_LABELS",
    "normalize_language", "language_label", "shows_lunar", "tr", "display_category",
    "weekday_header", "date_line", "calendar_header",
]
