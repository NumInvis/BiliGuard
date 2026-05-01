"""
配置管理模块
替代直接修改config.py的方案，使用JSON文件存储动态配置
"""
import json
import os
from pathlib import Path


class SettingsManager:
    """设置管理器"""
    
    def __init__(self, plugin_dir: str):
        self.settings_path = Path(plugin_dir) / "settings.json"
        self._settings = {}
        self._load()
    
    def _load(self):
        """从文件加载配置"""
        if self.settings_path.exists():
            try:
                with open(self.settings_path, "r", encoding="utf-8") as f:
                    self._settings = json.load(f)
            except (json.JSONDecodeError, IOError):
                self._settings = {}
        else:
            self._settings = {}
    
    def _save(self):
        """保存配置到文件"""
        try:
            with open(self.settings_path, "w", encoding="utf-8") as f:
                json.dump(self._settings, f, ensure_ascii=False, indent=2)
            return True
        except IOError:
            return False
    
    def get(self, key: str, default=None):
        """获取配置项"""
        return self._settings.get(key, default)
    
    def set(self, key: str, value) -> bool:
        """设置配置项"""
        self._settings[key] = value
        return self._save()
    
    def get_shop_items(self) -> dict:
        """获取商店商品配置"""
        return self._settings.get("shop_items", {})
    
    def set_shop_items(self, items: dict) -> bool:
        """设置商店商品配置"""
        self._settings["shop_items"] = items
        return self._save()
    
    def get_current_season(self) -> int:
        """获取当前赛季"""
        return self._settings.get("current_season", 1)
    
    def set_current_season(self, season: int) -> bool:
        """设置当前赛季"""
        self._settings["current_season"] = season
        return self._save()
    
    def get_season_password(self) -> str:
        """获取赛季密码"""
        return self._settings.get("season_password", "moningningning")
    
    def get_admin_ids(self) -> list:
        """获取管理员ID列表"""
        return self._settings.get("admin_ids", ["1312857963"])
    
    def is_admin(self, user_id: str) -> bool:
        """检查用户是否为管理员"""
        return str(user_id) in [str(uid) for uid in self.get_admin_ids()]
