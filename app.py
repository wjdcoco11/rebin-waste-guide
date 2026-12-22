from __future__ import annotations

import csv
import difflib
from pathlib import Path
from typing import Optional
import streamlit as st

try:
    from google import genai
except ImportError:
    genai = None


# CSV 파일에 반드시 있어야 하는 9개 기본 컬럼 목록 (confused_with, mistake_warning은 없으면 빈 값으로 처리)
REQUIRED_COLUMNS = [
    "item_id",
    "item_name",
    "search_aliases",
    "waste_category",
    "disposal_route",
    "disposal_method",
    "preparation",
    "cautions",
    "source_url",
]

# 대분류별 아이콘과 한 줄 설명 (한국어 기본)
CATEGORY_INFO = {
    "재활용품": ("♻️", "내용물을 비우고 헹군 뒤 재질별 수거함에 분리배출하는 품목입니다."),
    "일반쓰레기": ("🗑️", "재활용·사료화가 어려워 종량제봉투(소각용) 또는 불연성 마대에 버리는 품목입니다."),
    "음식물쓰레기": ("🍎", "물기와 이물질을 빼고 음식물 전용봉투·수거용기(RFID)에 버리는 품목입니다."),
    "전용수거함·무상수거": ("🔋", "건전지·형광등·폐가전 등 전용 수거함이나 무상방문수거를 이용하는 품목입니다."),
    "대형폐기물": ("🛋️", "종량제봉투에 담기 커서 구청 신고 후 스티커를 붙여 배출하는 품목입니다."),
    "유해폐기물": ("⚠️", "환경오염이나 위험을 막기 위해 약국·주민센터 등 지정 수거함에 버리는 품목입니다."),
}

# 대분류 한 줄 설명 다국어 번역
CATEGORY_DESC_I18N = {
    "재활용품": {
        "English": "Items to empty, rinse, and sort into recycling bins by material.",
        "中文": "倒空并冲洗后，按材质投入对应分类回收箱的物品。",
        "日本語": "中身を空にしてすすいだ後、素材別の資源回収ボックスに出す品目です。",
    },
    "일반쓰레기": {
        "English": "Items that cannot be recycled or composted; use standard or non-burnable bags.",
        "中文": "难以回收或堆肥，需投入标准计量垃圾袋或不可燃袋的物品。",
        "日本語": "資源化や飼料化が難しく、指定ごみ袋（可燃・不燃）で出す品目です。",
    },
    "음식물쓰레기": {
        "English": "Food waste drained of moisture and foreign matter for food waste bags or RFID bins.",
        "中文": "沥干水分并去除异物后，投入厨余专用袋或RFID回收箱的物品。",
        "日本語": "水気や異物を取り除いて生ごみ専用袋・RFID回収機に出す品目です。",
    },
    "전용수거함·무상수거": {
        "English": "Batteries, lamps, and electronics for dedicated bins or free pickup service.",
        "中文": "废电池、荧光灯、废家电等使用专用回收箱或免费上门回收的物品。",
        "日本語": "乾電池・蛍光灯・廃家電など専用回収箱や無料訪問回収を利用する品目です。",
    },
    "대형폐기물": {
        "English": "Oversized items requiring district office registration and a disposal fee sticker.",
        "中文": "体积过大无法装入垃圾袋，需向区政府申报并贴标签投放的物品。",
        "日本語": "指定ごみ袋に入らず、区庁へ申告して手数料ステッカーを貼って出す品目です。",
    },
    "유해폐기물": {
        "English": "Hazardous items like expired medicine for pharmacy or community center bins.",
        "中文": "为防止污染或危险，需投入药店或社区中心指定回收箱的物品。",
        "日本語": "環境汚染や事故を防ぐため、薬局・住民センター等の指定回収箱に出す品目です。",
    },
}

# 처음 실행 시 조회수가 없을 때 보여줄 기본 인기 품목 이름 5개
DEFAULT_POPULAR_NAMES = [
    "생수병",
    "탄산음료 페트병",
    "달걀껍데기",
    "컵라면 용기",
    "우산",
]

# 지원 언어 목록
SUPPORTED_LANGUAGES = ["한국어", "English", "中文", "日本語"]

# 언어별 번역 CSV 컬럼 접두어
LANG_PREFIX_MAP = {
    "English": "en",
    "中文": "zh",
    "日本語": "ja",
}

# 대분류 이름 다국어 번역
CATEGORY_NAME_I18N = {
    "재활용품": {"한국어": "재활용품", "English": "Recyclables", "中文": "可回收物", "日本語": "資源ごみ"},
    "일반쓰레기": {"한국어": "일반쓰레기", "English": "General Waste", "中文": "一般垃圾", "日本語": "一般ごみ"},
    "음식물쓰레기": {"한국어": "음식물쓰레기", "English": "Food Waste", "中文": "厨余垃圾", "日本語": "生ごみ"},
    "전용수거함·무상수거": {"한국어": "전용수거함·무상수거", "English": "Special Bins & Free Pickup", "中文": "专用回收箱·免费上门", "日本語": "専用回収箱·無料回収"},
    "대형폐기물": {"한국어": "대형폐기물", "English": "Bulky Waste", "中文": "大件垃圾", "日本語": "粗大ごみ"},
    "유해폐기물": {"한국어": "유해폐기물", "English": "Hazardous Waste", "中文": "有害垃圾", "日本語": "有害ごみ"},
}

# 소분류 필터 이름 다국어 번역
SUBGROUP_I18N = {
    "전체": {"English": "All", "中文": "全部", "日本語": "すべて"},
    "페트병": {"English": "PET Bottles", "中文": "PET塑料瓶", "日本語": "ペットボトル"},
    "플라스틱": {"English": "Plastics", "中文": "塑料类", "日本語": "プラスチック"},
    "종이·종이팩": {"English": "Paper & Cartons", "中文": "纸张·纸盒", "日本語": "紙·紙パック"},
    "유리병": {"English": "Glass Bottles", "中文": "玻璃瓶", "日本語": "ガラス瓶"},
    "캔·고철": {"English": "Cans & Scrap Metal", "中文": "易拉罐·废金属", "日本語": "缶·金属"},
    "비닐류": {"English": "Vinyl & Plastic Bags", "中文": "塑料袋·薄膜", "日本語": "ビニール類"},
    "스티로폼": {"English": "Styrofoam", "中文": "泡沫箱", "日本語": "発泡スチロール"},
    "의류·기타": {"English": "Clothes & Others", "中文": "旧衣物·其他", "日本語": "衣類·その他"},
    "뼈·껍데기(매립/일반)": {"English": "Bones & Hard Shells", "中文": "骨头·硬壳", "日本語": "骨·硬い殻"},
    "유리·도자기(불연성)": {"English": "Glass & Ceramics", "中文": "碎玻璃·陶瓷", "日本語": "ガラス·陶器(不燃)"},
    "음식물 제외 품목": {"English": "Non-Food-Waste Scraps", "中文": "非厨余残渣", "日本語": "生ごみ対象外"},
    "날카로운 물건": {"English": "Sharp Objects", "中文": "尖锐物品", "日本語": "刃物·鋭利物"},
    "생활 일반쓰레기": {"English": "Everyday General Trash", "中文": "日常一般垃圾", "日本語": "日常一般ごみ"},
}

# 외국어 검색어 -> 한국어 검색어 연결 사전 (기존 CSV를 수정하지 않고 다국어 검색 지원)
FOREIGN_QUERY_MAP = {
    # English
    "waterbottle": "생수병",
    "plasticbottle": "페트병",
    "petbottle": "페트병",
    "soda": "탄산음료 페트병",
    "can": "탄산음료 캔",
    "sodacan": "탄산음료 캔",
    "coffeecan": "커피 캔",
    "paper": "A4용지",
    "box": "골판지 상자",
    "cardboard": "골판지 상자",
    "milkcarton": "우유팩",
    "glass": "소주병",
    "glassbottle": "소주병",
    "glasscup": "유리컵",
    "brokenglass": "깨진 유리",
    "vinyl": "투명 비닐봉투",
    "plasticbag": "투명 비닐봉투",
    "styrofoam": "스티로폼 상자",
    "battery": "알칼리 건전지",
    "powerbank": "보조배터리",
    "fluorescent": "폐형광등",
    "bulb": "LED전구",
    "medicine": "먹다 남은 알약",
    "foodwaste": "남은 음식물",
    "eggshell": "달걀껍데기",
    "chickenbone": "닭뼈",
    "fishbone": "생선뼈",
    "banana": "바나나껍질",
    "apple": "사과껍질",
    "orange": "오렌지 껍질",
    "umbrella": "우산",
    "doll": "인형",
    "pillow": "베개",
    "blanket": "이불",
    "clothes": "헌옷",
    "shoes": "신발",
    "toothbrush": "칫솔",
    "tissue": "두루마리 화장지",
    "wettissue": "물티슈",
    "receipt": "영수증",
    "ramen": "컵라면 용기",
    "cupnoodle": "컵라면 용기",
    "charger": "휴대폰 충전기·케이블",
    "powerstrip": "멀티탭",
    "catsand": "벤토나이트 고양이 모래",
    "basketball": "농구공",
    "volleyball": "배구공",
    # 中文
    "塑料瓶": "페트병",
    "矿泉水瓶": "생수병",
    "易拉罐": "탄산음료 캔",
    "纸箱": "골판지 상자",
    "牛奶盒": "우유팩",
    "玻璃瓶": "소주병",
    "碎玻璃": "깨진 유리",
    "塑料袋": "투명 비닐봉투",
    "泡沫箱": "스티로폼 상자",
    "电池": "알칼리 건전지",
    "充电宝": "보조배터리",
    "荧光灯": "폐형광등",
    "过期药品": "먹다 남은 알약",
    "厨余垃圾": "남은 음식물",
    "鸡蛋壳": "달걀껍데기",
    "鸡骨头": "닭뼈",
    "香蕉皮": "바나나껍질",
    "雨伞": "우산",
    "玩偶": "인형",
    "枕头": "베개",
    "被子": "이불",
    "旧衣服": "헌옷",
    "牙刷": "칫솔",
    "湿巾": "물티슈",
    "方便面盒": "컵라면 용기",
    "充电器": "휴대폰 충전기·케이블",
    "插线板": "멀티탭",
    "猫砂": "벤토나이트 고양이 모래",
    # 日本語
    "ペットボトル": "페트병",
    "缶": "탄산음료 캔",
    "段ボール": "골판지 상자",
    "牛乳パック": "우유팩",
    "ガラス瓶": "소주병",
    "割れガラス": "깨진 유리",
    "ビニール袋": "투명 비닐봉투",
    "発泡スチロール": "스티로폼 상자",
    "電池": "알칼리 건전지",
    "モバイルバッテリー": "보조배터리",
    "蛍光灯": "폐형광등",
    "薬": "먹다 남은 알약",
    "生ごみ": "남은 음식물",
    "卵の殻": "달걀껍데기",
    "バナナの皮": "바나나껍질",
    "傘": "우산",
    "ぬいぐるみ": "인형",
    "枕": "베개",
    "布団": "이불",
    "古着": "헌옷",
    "歯ブラシ": "칫솔",
    "ウェットティッシュ": "물티슈",
    "カップ麺": "컵라면 용기",
    "充電器": "휴대폰 충전기·케이블",
    "猫砂": "벤토나이트 고양이 모래",
}

# UI 문구 다국어 사전
UI_TEXT = {
    "한국어": {
        "page_title": "스마트 분리배출 도우미",
        "app_title": "♻️ 스마트 분리배출 도우미",
        "sidebar_title": "♻️ 분리배출 도우미",
        "lang_label": "🌐 언어 선택 (Language)",
        "top5_title": "🔥 지금 많이 찾는 품목 TOP 5",
        "recent_title": "🕘 최근 확인한 품목 바로가기",
        "recent_empty": "아직 확인한 품목이 없습니다. 품목을 검색하면 여기에 바로가기가 생깁니다.",
        "principles_title": "💡 분리배출 4대 원칙",
        "why_title": "📖 왜 분리배출을 해야 할까요?",
        "home_btn": "🏠 처음으로 돌아가기",
        "home_banner": "**어디에 버려야 할지 헷갈릴 때 바로 검색하세요!**\n\n일상에서 자주 버리는 **{count}개 생활폐기물**의 버리는 곳과 잘못 버렸을 때 주의사항을 정리했습니다. 오타가 나도 비슷한 단어로 자동 추천해 주며, 검색된 품목들을 나란히 비교할 수도 있습니다.",
        "search_label": "🔍 버리려는 물건 이름을 입력하세요 (전체 품목 검색)",
        "search_placeholder": "예: 생수병, 김봉지, 농구공, 달걀껍질, 고구마, 유리컵, 치킨 뼈",
        "clear_btn": "지우기",
        "cat_section_title": "#### 📂 쓰레기 종류별로 찾아보기",
        "cat_section_desc": "원하는 쓰레기 종류를 누르면 해당 분류 안의 품목들을 한눈에 볼 수 있습니다.",
        "found_msg": "'{query}'와 관련된 품목 **{count}개**를 찾았습니다.",
        "more_results_note": "※ 상위 15개만 표시했습니다. 더 구체적인 단어를 입력하면 정확히 찾을 수 있습니다.",
        "typo_msg": "'{query}'와 정확히 일치하는 단어는 없지만, **오타 자동 보정**으로 가장 비슷한 품목을 찾았습니다. 혹시 아래 품목을 찾으셨나요?",
        "not_found_msg": "**'{query}'**와 직접 일치하는 품목을 찾지 못했습니다.\n\n대신 아래 기본 판별 기준표로 어떤 분류에 해당하는지 확인해 보세요.",
        "detail_route": "#### 🚮 어디에 버릴까요? (실제 배출 경로)",
        "detail_mistake": "#### 🚨 잘못 버리면 어떻게 될까요?",
        "detail_method": "#### 📝 어떻게 버릴까요?",
        "detail_prep": "#### ✅ 버리기 전 준비 체크",
        "detail_caution": "#### ⚠️ 주의사항",
        "detail_partner": "#### 🔄 헷갈리는 짝꿍 품목과 한눈에 비교하기",
        "compare_title": "⚖️ 검색된 품목 배출 방법 나란히 비교하기",
        "compare_select_label": "비교할 품목을 고르세요 (최대 3개)",
        "none_text": "없음",
        "not_found_item_error": "선택한 품목 정보를 찾을 수 없습니다.",
        "back_home": "🏠 처음으로 돌아가기",
        "ask_ai_btn": "🤖 AI에게 분리배출 방법 물어보기",
        "ai_spinner": "AI가 분리배출 방법을 확인하고 있습니다...",
        "ai_note": "※ 385개 기본 데이터에 없는 품목이라 Gemini AI가 생성한 참고 안내입니다. 지자체 세부 기준은 다를 수 있습니다.",
        "footer_note": "※ {count}개 품목 | 지역별 불연성 마대 색상·RFID·대형폐기물 수수료 기준은 지자체 안내에 따라 다를 수 있습니다.",
    },
    "English": {
        "page_title": "Smart Recycling Guide",
        "app_title": "♻️ Smart Recycling & Waste Guide",
        "sidebar_title": "♻️ Recycling Guide",
        "lang_label": "🌐 Language",
        "top5_title": "🔥 Popular Items TOP 5",
        "recent_title": "🕘 Recently Viewed",
        "recent_empty": "No items viewed yet. Search an item to see shortcuts here.",
        "principles_title": "💡 4 Core Recycling Rules",
        "why_title": "📖 Why Separate Waste?",
        "home_btn": "🏠 Back to Home",
        "home_banner": "**Not sure where to throw something away? Search right here!**\n\nIncludes **{count} everyday items** based on Korean waste separation rules, with typo suggestions, side-by-side comparisons, and mistake warnings.",
        "search_label": "🔍 Enter an item name (English or Korean)",
        "search_placeholder": "e.g., water bottle, battery, umbrella, eggshell, pillow",
        "clear_btn": "Clear",
        "cat_section_title": "#### 📂 Browse by Waste Category",
        "cat_section_desc": "Click a category below to browse all items inside it.",
        "found_msg": "Found **{count}** item(s) related to '{query}'.",
        "more_results_note": "※ Showing top 15 results. Enter a more specific keyword to narrow down.",
        "typo_msg": "No exact match for '{query}', but here are the closest suggestions:",
        "not_found_msg": "No direct match found for **'{query}'**.\n\nPlease check the general Korean waste guide below.",
        "detail_route": "#### 🚮 Where to Dispose (Disposal Route)",
        "detail_mistake": "#### 🚨 What Happens If Disposed Wrongly?",
        "detail_method": "#### 📝 How to Dispose",
        "detail_prep": "#### ✅ Preparation Checklist",
        "detail_caution": "#### ⚠️ Cautions",
        "detail_partner": "#### 🔄 Compare with Commonly Confused Item",
        "compare_title": "⚖️ Compare Search Results Side-by-Side",
        "compare_select_label": "Select items to compare (max 3)",
        "none_text": "None",
        "not_found_item_error": "Selected item could not be found.",
        "back_home": "🏠 Back to Home",
        "ask_ai_btn": "🤖 Ask AI How to Dispose",
        "ai_spinner": "Asking AI for disposal instructions...",
        "ai_note": "※ Not found in the 385-item dataset; generated by Gemini AI for reference. Local rules in Korea may vary.",
        "footer_note": "※ {count} items | Local non-burnable bag colors, RFID rules, and bulky waste fees may vary by municipality in Korea.",
    },
    "中文": {
        "page_title": "智能垃圾分类指南",
        "app_title": "♻️ 智能垃圾分类指南",
        "sidebar_title": "♻️ 垃圾分类助手",
        "lang_label": "🌐 选择语言 (Language)",
        "top5_title": "🔥 热门搜索 TOP 5",
        "recent_title": "🕘 最近查看的项目",
        "recent_empty": "暂无查看记录，搜索物品后会显示快捷按钮。",
        "principles_title": "💡 垃圾分类四大原则",
        "why_title": "📖 为什么要进行垃圾分类？",
        "home_btn": "🏠 返回首页",
        "home_banner": "**不知道垃圾该扔在哪里？立即搜索！**\n\n整理了韩国常见的 **{count}种生活垃圾** 的投放位置、注意事项及常见错误提醒，支持拼写纠错和对比查看。",
        "search_label": "🔍 请输入物品名称（支持中文或韩语）",
        "search_placeholder": "例如：矿泉水瓶、电池、雨伞、鸡蛋壳、枕头",
        "clear_btn": "清除",
        "cat_section_title": "#### 📂 按垃圾类别浏览",
        "cat_section_desc": "点击下方类别即可查看该分类下的所有物品。",
        "found_msg": "找到与 '{query}' 相关的 **{count}** 个物品。",
        "more_results_note": "※ 仅显示前15个结果，输入更具体的关键词可精准查找。",
        "typo_msg": "未找到完全匹配的 '{query}'，为您推荐最相近的物品：",
        "not_found_msg": "未找到与 **'{query}'** 直接匹配的物品。\n\n请参考下方韩国通用垃圾分类标准表。",
        "detail_route": "#### 🚮 投放到哪里？（实际投放渠道）",
        "detail_mistake": "#### 🚨 扔错了会怎样？（罚款·拒收提醒）",
        "detail_method": "#### 📝 如何投放？",
        "detail_prep": "#### ✅ 投放前准备清单",
        "detail_caution": "#### ⚠️ 注意事项",
        "detail_partner": "#### 🔄 易混淆物品对比",
        "compare_title": "⚖️ 并排对比搜索结果",
        "compare_select_label": "选择要对比的物品（最多3个）",
        "none_text": "无",
        "not_found_item_error": "未找到所选物品信息。",
        "back_home": "🏠 返回首页",
        "ask_ai_btn": "🤖 询问 AI 如何分类投放",
        "ai_spinner": "AI 正在查询分类方法...",
        "ai_note": "※ 未在385项数据中找到，以下为 Gemini AI 生成的参考说明，具体标准可能因地区而异。",
        "footer_note": "※ 共 {count} 项 | 不可燃垃圾袋颜色、RFID及大件垃圾费用可能因韩国各地方政府规定而异。",
    },
    "日本語": {
        "page_title": "スマート分別ガイド",
        "app_title": "♻️ スマート分別・ごみ出しガイド",
        "sidebar_title": "♻️ 分別ガイド",
        "lang_label": "🌐 言語選択 (Language)",
        "top5_title": "🔥 よく検索される品目 TOP 5",
        "recent_title": "🕘 最近確認した品目",
        "recent_empty": "まだ履歴がありません。検索するとここにショートカットが表示されます。",
        "principles_title": "💡 分別の4大原則",
        "why_title": "📖 なぜ分別が必要ですか？",
        "home_btn": "🏠 ホームに戻る",
        "home_banner": "**どこに捨てるか迷ったらすぐ検索！**\n\n韓国の生活ごみ **{count}品目** の出し方・注意点・誤廃棄時の警告をまとめました。入力ミス補正や品目比較にも対応しています。",
        "search_label": "🔍 捨てたい物の名前を入力してください（日本語・韓国語対応）",
        "search_placeholder": "例：ペットボトル、電池、傘、卵の殻、枕",
        "clear_btn": "クリア",
        "cat_section_title": "#### 📂 ごみの種類から探す",
        "cat_section_desc": "下のカテゴリーを押すと、中の品目一覧を確認できます。",
        "found_msg": "'{query}' に関連する品目が **{count}件** 見つかりました。",
        "more_results_note": "※ 上位15件を表示しています。より具体的な語句を入力すると絞り込めます。",
        "typo_msg": "'{query}' に完全一致する品目はありませんが、近い候補が見つかりました：",
        "not_found_msg": "**'{query}'** に直接一致する品目が見つかりませんでした。\n\n下の韓国共通分別基準表をご参照ください。",
        "detail_route": "#### 🚮 どこに捨てる？（排出場所）",
        "detail_mistake": "#### 🚨 間違えて捨てるとどうなる？",
        "detail_method": "#### 📝 捨て方（排出方法）",
        "detail_prep": "#### ✅ 捨てる前のチェックリスト",
        "detail_caution": "#### ⚠️ 注意事項",
        "detail_partner": "#### 🔄 間違いやすい品目との比較",
        "compare_title": "⚖️ 検索結果を並べて比較する",
        "compare_select_label": "比較する品目を選択（最大3件）",
        "none_text": "なし",
        "not_found_item_error": "選択した品目が見つかりませんでした。",
        "back_home": "🏠 ホームに戻る",
        "ask_ai_btn": "🤖 AIに分別方法を聞いてみる",
        "ai_spinner": "AIが分別方法を確認しています...",
        "ai_note": "※ 385品目データにないため Gemini AI が生成した参考案内です。自治体により基準が異なる場合があります。",
        "footer_note": "※ {count}品目 | 不燃ごみ袋の色・RFID・粗大ごみ手数料は韓国の各自治体により異なる場合があります。",
    },
}


def t(key: str, **kwargs: object) -> str:
    """현재 선택된 언어에 맞는 UI 문구를 반환합니다."""
    lang = get_current_language()
    lang_dict = UI_TEXT.get(lang, UI_TEXT["한국어"])
    template = lang_dict.get(key, UI_TEXT["한국어"].get(key, ""))
    if kwargs:
        return template.format(**kwargs)
    return template


def get_current_language() -> str:
    """사이드바 언어 선택 위젯의 현재 값을 그대로 반환합니다."""
    value = st.session_state.get("language", "한국어")
    value = str(value).strip()
    return value if value in SUPPORTED_LANGUAGES else "한국어"



def translate_category(cat: str) -> str:
    """대분류 이름을 현재 선택된 언어로 표시합니다."""
    lang = get_current_language()
    if cat in CATEGORY_NAME_I18N:
        return CATEGORY_NAME_I18N[cat].get(lang, cat)
    return cat


def translate_category_desc(cat: str, default_desc: str) -> str:
    """대분류 설명을 현재 선택된 언어로 반환합니다."""
    lang = get_current_language()
    if lang == "한국어":
        return default_desc
    return CATEGORY_DESC_I18N.get(cat, {}).get(lang, default_desc)
def translate_subgroup(sub_group: str) -> str:
    """소분류 필터 이름을 현재 선택된 언어로 반환합니다."""
    lang = get_current_language()
    if lang == "한국어":
        return sub_group
    return SUBGROUP_I18N.get(sub_group, {}).get(lang, sub_group)


def get_csv_path() -> Path:
    """실행 위치와 관계없이 data 폴더 또는 현재 폴더의 최신 CSV 파일 경로를 찾습니다."""
    base_dir = Path(__file__).resolve().parent
    candidates = [
        base_dir / "data" / "korea_waste_items_385.csv",
        base_dir / "korea_waste_items_385.csv",
        base_dir / "data" / "korea_waste_items_v2.csv",
        base_dir / "korea_waste_items_v2.csv",
        base_dir / "data" / "korea_waste_items_realworld.csv",
        base_dir / "korea_waste_items_realworld.csv",
    ]
    for path in candidates:
        if path.exists():
            return path
    return candidates[0]


def get_translations_path() -> Path:
    """다국어 번역 CSV(korea_waste_translations.csv) 파일 경로를 찾습니다."""
    base_dir = Path(__file__).resolve().parent
    candidates = [
        base_dir / "data" / "korea_waste_translations.csv",
        base_dir / "korea_waste_translations.csv",
    ]
    for path in candidates:
        if path.exists():
            return path
    return candidates[0]


def load_translations(csv_path: Path) -> dict[str, dict[str, str]]:
    """item_id를 키로 하는 다국어 번역 딕셔너리를 불러옵니다."""
    if not csv_path.exists():
        return {}

    translations: dict[str, dict[str, str]] = {}
    with open(csv_path, mode="r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        for row in reader:
            item_id = (row.get("item_id") or "").strip()
            if item_id:
                translations[item_id] = {
                    k: (v if v is not None else "") for k, v in row.items()
                }
    return translations


def get_localized_item_text(
    item: dict[str, str],
    field: str,
    translations: Optional[dict[str, dict[str, str]]] = None,
) -> str:
    """현재 선택된 언어에 맞는 품목 텍스트를 반환합니다(한국어면 원본 CSV 그대로 반환)."""
    lang = get_current_language()
    korean_value = item.get(field, "")
    if lang == "한국어" or not translations:
        return korean_value

    prefix = LANG_PREFIX_MAP.get(lang)
    if not prefix:
        return korean_value

    field_suffix_map = {
        "item_name": "name",
        "disposal_route": "route",
        "disposal_method": "method",
        "preparation": "prep",
        "cautions": "cautions",
        "mistake_warning": "warning",
    }
    suffix = field_suffix_map.get(field)
    if not suffix:
        return korean_value

    item_trans = translations.get(item.get("item_id", ""), {})
    translated = item_trans.get(f"{prefix}_{suffix}", "").strip()
    return translated if translated else korean_value


def get_counts_file_path() -> Path:
    """인기 검색어 TOP 5를 저장할 로컬 CSV 파일 경로를 반환합니다."""
    return Path(__file__).resolve().parent / "search_counts.csv"


def normalize_query(text: str) -> str:
    """검색어의 앞뒤·내부 공백을 제거하고 영문을 소문자로 통일합니다."""
    if not text:
        return ""
    no_spaces = "".join(text.strip().split())
    return no_spaces.lower()


def resolve_foreign_query(user_query: str) -> str:
    """영어·중국어·일본어 대표 검색어가 들어오면 대응되는 한국어 검색어로 변환합니다."""
    norm = normalize_query(user_query)
    if norm in FOREIGN_QUERY_MAP:
        return FOREIGN_QUERY_MAP[norm]
    return user_query

# ==================== 무료 자연어 검색 ====================

NATURAL_QUERY_RULES = {
    # 생수병
    "물을 다 마신 투명한 병": "생수병",
    "다 마신 생수병": "생수병",
    "투명한 물병": "생수병",
    "투명한 페트병": "생수병",
    "물 마시고 남은 병": "생수병",

    # 스티로폼 완충재
    "택배 상자 안에 있는 하얀 완충재": "스티로폼 완충재",
    "택배 안에 들어 있는 하얀 완충재": "스티로폼 완충재",
    "하얀색 완충재": "스티로폼 완충재",
    "전자제품 포장 완충재": "스티로폼 완충재",

    # 달걀껍데기
    "계란을 깨고 남은 껍데기": "달걀껍데기",
    "계란 깨고 남은 껍질": "달걀껍데기",
    "달걀을 깨고 남은 껍데기": "달걀껍데기",

    # 플라스틱 용기
    "배달 음식을 담았던 플라스틱 통": "배달음식 플라스틱 용기",
    "배달 음식 플라스틱 용기": "배달음식 플라스틱 용기",
    "음식 포장 플라스틱 통": "배달음식 플라스틱 용기",

    # 플라스틱 반찬통
    "반찬을 담는 플라스틱 통": "플라스틱 반찬통",
    "집에서 쓰는 반찬통": "플라스틱 반찬통",
}


def resolve_natural_query(user_query: str) -> str:
    """일상적인 표현을 기존 CSV에 등록된 품목 검색어로 변환합니다."""
    normalized = normalize_query(user_query)

    # 등록된 자연어 표현과 일치하는지 확인
    for phrase, item_name in NATURAL_QUERY_RULES.items():
        if normalize_query(phrase) in normalized:
            return item_name

    # 해당하는 표현이 없으면 원래 검색어 유지
    return user_query


def split_pipe_text(value: Optional[str]) -> list[str]:
    """파이프('|')로 구분된 문자열을 리스트로 나눕니다."""
    if not value:
        return []
    parts = []
    for part in value.split("|"):
        cleaned = part.strip()
        if cleaned:
            parts.append(cleaned)
    return parts


def load_waste_items(csv_path: Path) -> list[dict[str, str]]:
    """UTF-8-SIG 인코딩의 CSV 파일을 읽어 품목 리스트로 반환합니다."""
    if not csv_path.exists():
        raise FileNotFoundError(f"데이터 파일을 찾을 수 없습니다: {csv_path}")

    with open(csv_path, mode="r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None:
            raise ValueError("CSV 파일 헤더를 읽을 수 없습니다.")

        missing_cols = [col for col in REQUIRED_COLUMNS if col not in reader.fieldnames]
        if missing_cols:
            raise ValueError(f"CSV에 필수 컬럼이 빠져 있습니다: {', '.join(missing_cols)}")

        items = []
        for row in reader:
            cleaned_row = {key: (val if val is not None else "") for key, val in row.items()}
            items.append(cleaned_row)
        return items


def load_search_counts() -> dict[str, int]:
    """로컬 search_counts.csv에서 품목별 검색/클릭 횟수를 읽어옵니다."""
    counts_path = get_counts_file_path()
    if not counts_path.exists():
        return {}

    counts: dict[str, int] = {}
    with open(counts_path, mode="r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        for row in reader:
            item_id = row.get("item_id", "").strip()
            count_str = row.get("count", "0").strip()
            if item_id and count_str.isdigit():
                counts[item_id] = int(count_str)
    return counts


def increment_search_count(item_id: str) -> None:
    """품목을 확인할 때마다 검색 횟수를 1 올려 search_counts.csv에 저장합니다."""
    if not item_id:
        return

    counts = load_search_counts()
    counts[item_id] = counts.get(item_id, 0) + 1

    counts_path = get_counts_file_path()
    with open(counts_path, mode="w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["item_id", "count"])
        for cid, cnt in counts.items():
            writer.writerow([cid, cnt])


def get_top_popular_items(items: list[dict[str, str]], items_by_id: dict[str, dict[str, str]], limit: int = 5) -> list[dict[str, str]]:
    """인기 검색어 TOP 5 품목 리스트를 반환합니다(기록이 부족하면 기본 추천 품목으로 채움)."""
    counts = load_search_counts()
    sorted_ids = sorted(counts.keys(), key=lambda cid: counts[cid], reverse=True)

    top_items: list[dict[str, str]] = []
    seen_ids: set[str] = set()

    for cid in sorted_ids:
        if cid in items_by_id and cid not in seen_ids:
            top_items.append(items_by_id[cid])
            seen_ids.add(cid)
            if len(top_items) == limit:
                return top_items

    items_by_name = {item["item_name"]: item for item in items}
    for default_name in DEFAULT_POPULAR_NAMES:
        if default_name in items_by_name:
            cand = items_by_name[default_name]
            if cand["item_id"] not in seen_ids:
                top_items.append(cand)
                seen_ids.add(cand["item_id"])
                if len(top_items) == limit:
                    break

    return top_items


def get_normalized_terms(
    item: dict[str, str],
    translations: Optional[dict[str, dict[str, str]]] = None,
) -> list[str]:
    """품목명, search_aliases, 다국어 번역 품목명을 합쳐 정규화된 검색어 목록을 만듭니다."""
    terms = []
    item_name_norm = normalize_query(item.get("item_name", ""))
    if item_name_norm:
        terms.append(item_name_norm)

    for alias in split_pipe_text(item.get("search_aliases", "")):
        alias_norm = normalize_query(alias)
        if alias_norm and alias_norm not in terms:
            terms.append(alias_norm)

    if translations:
        item_trans = translations.get(item.get("item_id", ""), {})
        for col in ("en_name", "zh_name", "ja_name"):
            trans_norm = normalize_query(item_trans.get(col, ""))
            if trans_norm and trans_norm not in terms:
                terms.append(trans_norm)
    return terms


def find_related_items(
    items: list[dict[str, str]],
    user_query: str,
    translations: Optional[dict[str, dict[str, str]]] = None,
) -> list[dict[str, str]]:
    """정확 일치가 없을 때 띄어쓰기 단어(토큰) 단위로 품목명·별칭·번역명을 점수순 검색합니다."""
    normalized_full = normalize_query(user_query)
    if len(normalized_full) < 2:
        return []

    raw_tokens = [tok.lower() for tok in user_query.strip().split() if tok.strip()]
    scored_results: list[tuple[int, dict[str, str]]] = []

    for item in items:
        item_name_norm = normalize_query(item.get("item_name", ""))
        alias_norms = [normalize_query(a) for a in split_pipe_text(item.get("search_aliases", ""))]

        trans_norms: list[str] = []
        if translations:
            item_trans = translations.get(item.get("item_id", ""), {})
            for col in ("en_name", "zh_name", "ja_name"):
                t_val = normalize_query(item_trans.get(col, ""))
                if t_val:
                    trans_norms.append(t_val)

        combined_text = " ".join([item_name_norm] + alias_norms + trans_norms)

        score = 0
        if normalized_full in item_name_norm or (len(item_name_norm) >= 2 and item_name_norm in normalized_full):
            score += 100
        elif any(normalized_full in tn or (len(tn) >= 2 and tn in normalized_full) for tn in trans_norms):
            score += 90
        elif any(normalized_full in a or (len(a) >= 2 and a in normalized_full) for a in alias_norms if a):
            score += 70

        matched_tokens = 0
        for tok in raw_tokens:
            if tok in item_name_norm:
                score += 25
                matched_tokens += 1
            elif tok in combined_text:
                score += 15
                matched_tokens += 1

        if len(raw_tokens) >= 2 and matched_tokens == len(raw_tokens):
            score += 40

        if score > 0:
            scored_results.append((score, item))

    scored_results.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in scored_results]


def find_typo_suggestions(
    items: list[dict[str, str]],
    user_query: str,
    max_results: int = 5,
    translations: Optional[dict[str, dict[str, str]]] = None,
) -> list[dict[str, str]]:
    """정확 일치와 연관 검색에서 못 찾았을 때 Python 표준 difflib로 오타를 자동 보정합니다."""
    normalized = normalize_query(user_query)
    if len(normalized) < 2:
        return []

    term_to_items: dict[str, list[dict[str, str]]] = {}
    for item in items:
        for term in get_normalized_terms(item, translations):
            if term not in term_to_items:
                term_to_items[term] = []
            term_to_items[term].append(item)

    close_terms = difflib.get_close_matches(
        normalized,
        list(term_to_items.keys()),
        n=10,
        cutoff=0.65,
    )

    suggested_items: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for term in close_terms:
        for item in term_to_items[term]:
            if item["item_id"] not in seen_ids:
                suggested_items.append(item)
                seen_ids.add(item["item_id"])
                if len(suggested_items) >= max_results:
                    return suggested_items

    return suggested_items



def search_waste_items(
    items: list[dict[str, str]],
    user_query: str,
    translations: Optional[dict[str, dict[str, str]]] = None,
) -> tuple[str, list[dict[str, str]]]:
    """
    사용자 검색어로 3단계 검색을 수행합니다.
    한국어, 영어, 중국어, 일본어 검색을 지원합니다.
    """
    foreign_query = resolve_foreign_query(user_query)
    natural_query = resolve_natural_query(foreign_query)

    query_candidates = []

    for candidate in (natural_query, foreign_query, user_query):
        if candidate and normalize_query(candidate) not in {
            normalize_query(existing) for existing in query_candidates
        }:
            query_candidates.append(candidate)

    if not query_candidates or not normalize_query(query_candidates[0]):
        return "empty", []

    for effective_query in query_candidates:
        normalized = normalize_query(effective_query)

        if not normalized:
            continue

        exact_matches = []

        for item in items:
            if normalized in get_normalized_terms(item, translations):
                exact_matches.append(item)

        if exact_matches:
            return "exact", exact_matches

        related_matches = find_related_items(
            items, effective_query, translations
        )

        if related_matches:
            return "related", related_matches

        typo_matches = find_typo_suggestions(
            items,
            effective_query,
            translations=translations
        )

        if typo_matches:
            return "typo", typo_matches

    return "not_found", []


def find_item_by_ai(
    user_query: str,
    items: list[dict[str, str]],
) -> Optional[dict[str, str]]:
    """AI가 자연어 질문을 이해해 기존 CSV의 품목을 찾아줍니다."""

    api_key = ""
    try:
        api_key = str(
            st.secrets.get("GEMINI_API_KEY", "")
        ).strip()
    except Exception:
        api_key = ""

    if not api_key:
        st.warning(
            "Gemini API 키가 설정되지 않았습니다. "
            "기존 품목 검색 기능을 이용해 주세요."
        )
        return None

    if genai is None:
        st.warning(
            "google-genai 패키지를 설치해 주세요."
        )
        return None

    # 실제 CSV에 등록된 품목명만 AI에게 전달
    item_names = [
        item["item_name"]
        for item in items
        if item.get("item_name", "").strip()
    ]

    prompt = f"""
당신은 한국의 분리배출 품목 검색 도우미입니다.

사용자의 질문:
{user_query}

아래는 실제 데이터베이스에 등록된 품목 목록입니다.
{chr(10).join(item_names)}

작업:
1. 사용자가 말한 물건이 무엇인지 이해하세요.
2. 목록에서 가장 적합한 품목 하나를 선택하세요.
3. 반드시 목록에 실제로 존재하는 품목명만 출력하세요.
4. 적합한 품목이 없으면 NONE만 출력하세요.
5. 설명이나 다른 문장은 출력하지 마세요.

출력 형식:
품목명 또는 NONE
"""

    try:
        client = genai.Client(api_key=api_key)

        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
        )

        selected_name = (response.text or "").strip()
        selected_name = selected_name.strip('"').strip("'")

        if selected_name == "NONE":
            return None

        # AI가 선택한 품목이 실제 CSV에 있는지 다시 검증
        for item in items:
            if item["item_name"].strip() == selected_name:
                return item

        return None

    except Exception as error:
        st.error(f"AI 검색 중 오류가 발생했습니다: {error}")
        return None

def get_subgroup_name(item: dict[str, str]) -> str:
    """대분류 안에서 품목을 보기 쉽게 소분류 이름으로 묶어줍니다."""
    cat = item.get("waste_category", "")
    name = item.get("item_name", "")
    route = item.get("disposal_route", "")

    if cat == "재활용품":
        if "페트병" in name:
            return "페트병"
        if any(k in name or k in route for k in ["플라스틱", "샴푸", "린스", "바디워시", "세제", "요구르트", "배달", "반찬통", "치약"]):
            return "플라스틱"
        if any(k in name or k in route for k in ["팩", "상자", "신문", "책", "노트", "잡지", "종이", "A4"]):
            return "종이·종이팩"
        if "유리병" in name or "소주병" in name or "맥주병" in name or "와인병" in name or "잼병" in name:
            return "유리병"
        if any(k in name or k in route for k in ["캔", "부탄가스", "살충제", "냄비", "프라이팬", "철사", "못", "나사", "공구", "고철", "텀블러", "분유통", "손톱깎이"]):
            return "캔·고철"
        if any(k in name or k in route for k in ["비닐", "봉지", "지퍼백", "에어캡", "물 아이스팩"]):
            return "비닐류"
        if "스티로폼" in name or "트레이" in name:
            return "스티로폼"
        return "의류·기타"

    if cat == "일반쓰레기":
        if "불연성" in route or "매립용" in route:
            if any(k in name for k in ["뼈", "껍데기", "껍질"]):
                return "뼈·껍데기(매립/일반)"
            return "유리·도자기(불연성)"
        if any(k in name for k in ["씨", "껍질", "뿌리", "옥수수", "티백", "찌꺼기", "껍데기"]):
            return "음식물 제외 품목"
        if any(k in name for k in ["칼", "가위", "면도기", "압정", "바늘"]):
            return "날카로운 물건"
        return "생활 일반쓰레기"

    return "전체"


# ==================== 세션 상태 & 화면 이동 함수 ====================

def init_session_state() -> None:
    """앱 처음 실행 시 필요한 세션 상태를 초기화합니다."""
    defaults = {
        "language": "한국어",
        "page_mode": "home",
        "selected_category": "",
        "selected_sub_group": "전체",
        "selected_item_id": "",
        "search_input": "",
        "category_search_input": "",
        "recent_item_ids": [],
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def record_recent_item(item_id: str) -> None:
    """최근 확인한 품목 ID를 최대 5개까지 저장합니다."""
    if not item_id:
        return
    current = st.session_state.get("recent_item_ids", [])
    updated = [rid for rid in current if rid != item_id]
    st.session_state["recent_item_ids"] = [item_id] + updated[:4]


def go_home() -> None:
    """첫 화면(표지 + 전체 검색 + 대분류)으로 이동합니다."""
    st.session_state["page_mode"] = "home"
    st.session_state["selected_item_id"] = ""


def go_category(category_name: str) -> None:
    """선택한 대분류 화면으로 이동합니다."""
    st.session_state["page_mode"] = "category"
    st.session_state["selected_category"] = category_name
    st.session_state["selected_sub_group"] = "전체"
    st.session_state["category_search_input"] = ""
    st.session_state["selected_item_id"] = ""


def open_item_detail(item_id: str, from_category: str = "") -> None:
    """선택한 품목의 상세 안내 화면으로 이동하고 최근 검색·인기 검색어를 기록합니다."""
    record_recent_item(item_id)
    increment_search_count(item_id)
    st.session_state["selected_item_id"] = item_id
    if from_category:
        st.session_state["selected_category"] = from_category
    st.session_state["page_mode"] = "detail"


def set_home_search(query: str) -> None:
    """메인 검색창 입력값을 설정합니다."""
    st.session_state["search_input"] = query


def set_subgroup(sub_group: str) -> None:
    """대분류 화면 안의 소분류 필터를 변경합니다."""
    st.session_state["selected_sub_group"] = sub_group


# ==================== 공통 UI 렌더링 함수 ====================

def render_category_badge(category: str) -> None:
    """쓰레기 분류에 따라 색상 배지를 표시합니다."""
    label = translate_category(category)
    if category == "재활용품":
        st.success(f"**{label}**")
    elif category == "음식물쓰레기":
        st.info(f"**{label}**")
    elif category == "일반쓰레기":
        st.warning(f"**{label}**")
    elif category == "유해폐기물":
        st.error(f"**{label}**")
    else:
        st.info(f"**{label}**")


def render_confused_partner_comparison(
    item: dict[str, str],
    items_by_name: dict[str, dict[str, str]],
    translations: dict[str, dict[str, str]],
) -> None:
    """헷갈리는 짝꿍 품목과 현재 품목을 나란히 비교해 줍니다."""
    partner_name = item.get("confused_with", "").strip()
    if not partner_name or partner_name not in items_by_name:
        return

    partner = items_by_name[partner_name]
    st.divider()
    st.markdown(t("detail_partner"))

    item_disp_name = get_localized_item_text(item, "item_name", translations)
    item_disp_route = get_localized_item_text(item, "disposal_route", translations)
    item_disp_method = get_localized_item_text(item, "disposal_method", translations)

    partner_disp_name = get_localized_item_text(partner, "item_name", translations)
    partner_disp_route = get_localized_item_text(partner, "disposal_route", translations)
    partner_disp_method = get_localized_item_text(partner, "disposal_method", translations)

    col_left, col_right = st.columns(2)
    with col_left:
        st.markdown(f"**{item_disp_name}**")
        st.write(f"- {translate_category(item['waste_category'])}")
        st.write(f"- {item_disp_route}")
        st.write(f"- {item_disp_method}")

    with col_right:
        st.markdown(f"**{partner_disp_name}**")
        st.write(f"- {translate_category(partner['waste_category'])}")
        st.write(f"- {partner_disp_route}")
        st.write(f"- {partner_disp_method}")
        st.button(
            f"👉 {partner_disp_name}",
            key=f"partner_btn_{item['item_id']}_{partner['item_id']}",
            on_click=open_item_detail,
            args=(partner["item_id"], ""),
            use_container_width=True,
        )


def render_search_results_comparison(
    matched_items: list[dict[str, str]],
    translations: dict[str, dict[str, str]],
) -> None:
    """검색 결과 비교 기능: 검색된 여러 품목의 배출 방법을 나란히 비교합니다."""
    if len(matched_items) < 2:
        return

    with st.expander(t("compare_title"), expanded=True):
        matched_by_id = {item["item_id"]: item for item in matched_items}
        option_ids = [item["item_id"] for item in matched_items]
        default_ids = option_ids[:3]

        selected_ids = st.multiselect(
            t("compare_select_label"),
            options=option_ids,
            default=default_ids,
            format_func=lambda cid: get_localized_item_text(matched_by_id[cid], "item_name", translations),
            max_selections=3,
            key="compare_multiselect",
        )

        selected_items = [matched_by_id[cid] for cid in selected_ids if cid in matched_by_id]
        if not selected_items:
            return

        cols = st.columns(len(selected_items))
        for idx, c_item in enumerate(selected_items):
            c_name = get_localized_item_text(c_item, "item_name", translations)
            c_route = get_localized_item_text(c_item, "disposal_route", translations)
            c_method = get_localized_item_text(c_item, "disposal_method", translations)
            c_warning = get_localized_item_text(c_item, "mistake_warning", translations)

            with cols[idx]:
                st.markdown(f"##### 📌 {c_name}")
                render_category_badge(c_item["waste_category"])
                st.write(f"**{c_route}**")
                st.write(c_method)
                if c_warning:
                    st.caption(f"⚠️ {c_warning}")
                st.button(
                    f"👉 {c_name}",
                    key=f"compare_detail_{c_item['item_id']}",
                    on_click=open_item_detail,
                    args=(c_item["item_id"], ""),
                    use_container_width=True,
                )


def render_item_detail_card(
    item: dict[str, str],
    items_by_name: dict[str, dict[str, str]],
    translations: dict[str, dict[str, str]],
    key_prefix: str = "detail",
) -> None:
    """품목 1개의 상세 분리배출 정보를 출력합니다."""
    disp_name = get_localized_item_text(item, "item_name", translations)
    disp_route = get_localized_item_text(item, "disposal_route", translations)
    disp_method = get_localized_item_text(item, "disposal_method", translations)
    disp_prep = get_localized_item_text(item, "preparation", translations)
    disp_cautions = get_localized_item_text(item, "cautions", translations)
    disp_warning = get_localized_item_text(item, "mistake_warning", translations).strip()

    st.subheader(f"📌 {disp_name}")
    render_category_badge(item.get("waste_category", ""))

    st.markdown(t("detail_route"))
    st.info(f"**{disp_route}**")

    if disp_warning:
        st.markdown(t("detail_mistake"))
        st.error(disp_warning)

    st.markdown(t("detail_method"))
    st.write(disp_method)

    col1, col2 = st.columns(2)
    with col1:
        st.markdown(t("detail_prep"))
        prep_list = split_pipe_text(disp_prep)
        if prep_list:
            for idx, step in enumerate(prep_list):
                st.checkbox(step, key=f"{key_prefix}_{item.get('item_id', '')}_prep_{idx}")
        else:
            st.write(f"- {t('none_text')}")

    with col2:
        st.markdown(t("detail_caution"))
        caution_list = split_pipe_text(disp_cautions)
        if caution_list:
            for caution in caution_list:
                st.write(f"- {caution}")
        else:
            st.write(f"- {t('none_text')}")

    aliases = split_pipe_text(item.get("search_aliases", ""))
    if aliases and st.session_state.get("language", "한국어") == "한국어":
        st.caption(f"🔎 {', '.join(aliases)}")

    source_url = item.get("source_url", "").strip()
    if source_url:
        st.markdown(f"🔗 [{source_url}]({source_url})")

    render_confused_partner_comparison(item, items_by_name, translations)


def render_item_button_grid(
    items_to_show: list[dict[str, str]],
    key_prefix: str,
    translations: dict[str, dict[str, str]],
    from_category: str = "",
) -> None:
    """품목 목록을 클릭하기 쉬운 3열 버튼 그리드로 표시합니다."""
    for row_start in range(0, len(items_to_show), 3):
        row_items = items_to_show[row_start : row_start + 3]
        cols = st.columns(3)
        for idx, item in enumerate(row_items):
            disp_name = get_localized_item_text(item, "item_name", translations)
            cols[idx].button(
                disp_name,
                key=f"{key_prefix}_{item['item_id']}",
                on_click=open_item_detail,
                args=(item["item_id"], from_category),
                use_container_width=True,
            )


def ask_ai_for_waste(user_query: str, lang: str) -> str:
    """CSV에 없는 품목이 검색되었을 때 Gemini API로 분리배출 방법을 물어봅니다."""
    api_key = ""
    try:
        api_key = str(st.secrets.get("GEMINI_API_KEY", "")).strip()
    except Exception:
        api_key = ""

    if not api_key:
        return "⚠️ `.streamlit/secrets.toml` 파일에 `GEMINI_API_KEY`를 먼저 설정해 주세요."
    if genai is None:
        return "⚠️ `google-genai` 패키지가 설치되어 있지 않습니다. 터미널에서 `pip install google-genai`를 실행해 주세요."

    prompt = (
        f"당신은 한국의 생활폐기물 분리배출 도우미입니다.\n"
        f"사용자가 '{user_query}'의 분리배출 방법을 물어보았습니다.\n"
        f"한국 분리배출 기준에 맞게 아래 4가지를 {lang} 언어로 간단명료하게 알려주세요:\n"
        f"1. 분류 (재활용품 / 일반쓰레기 / 음식물쓰레기 / 전용수거함 / 대형폐기물 / 유해폐기물 중 선택)\n"
        f"2. 버리는 곳 (실제 배출 경로)\n"
                f"3. 버리는 방법 및 준비사항\n"
        f"4. 주의사항"
    )
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    return response.text or "답변을 생성하지 못했습니다."


def render_general_fallback_guide(user_query: str) -> None:
    """검색 결과가 없을 때 기본 판별 기준표를 안내합니다."""
    st.warning(t("not_found_msg", query=user_query))
    lang = get_current_language()
    if lang == "English":
        st.markdown(
            """
| Category | Examples | Where to Dispose |
|---|---|---|
| **Recyclables** | Rinsed PET bottles, plastics, paper, cartons, glass, cans, vinyl | Recycling bins (Clear PET separate) |
| **Food Waste** | Drained food scraps, fruit peels (no bones/shells) | Pink food waste bag or RFID bin |
| **General (Burnable)** | Tissues, wet wipes, straws, cup noodles, rubber gloves, tea bags | Standard pay-as-you-throw bag |
| **General (Non-burnable)** | Broken glass, ceramic, bones, eggshells, seashells | Non-burnable sack (Marip-yong) |
| **Special / Free Pickup** | Batteries, fluorescent lamps, chargers, home appliances | Dedicated bins or Free pickup (☎1599-0903) |
| **Bulky / Hazardous** | Furniture, blankets, luggage / expired medicine | District office sticker / Pharmacy box |
            """
        )
    elif lang == "中文":
        st.markdown(
            """
| 分类 | 物品示例 | 投放位置 |
|---|---|---|
| **可回收物** | 洗净的塑料瓶、纸张、牛奶盒、玻璃瓶、易拉罐、塑料袋 | 分类回收箱（透明PET瓶单独） |
| **厨余垃圾** | 沥干水分的剩饭菜、软果皮（不含骨头、硬壳） | 厨余垃圾专用袋或RFID回收箱 |
| **一般垃圾（可燃）** | 纸巾、湿巾、吸管、泡面碗、橡胶手套、茶包 | 标准计量垃圾袋 |
| **一般垃圾（不可燃）** | 碎玻璃、陶瓷、骨头、鸡蛋壳、贝壳 | 不可燃专用垃圾袋（填埋用） |
| **专用箱·免费回收** | 废电池、荧光灯、充电器、家电 | 专用回收箱或免费上门回收(☎1599-0903) |
| **大件·有害垃圾** | 家具、被子、行李箱 / 过期药品 | 区政府申报贴纸 / 药店回收箱 |
            """
        )
    elif lang == "日本語":
        st.markdown(
            """
| 分別 | 品目例 | 出し方 |
|---|---|---|
| **資源ごみ** | 洗ったペットボトル、紙、紙パック、ガラス瓶、缶、ビニール | 種類別回収ボックス（透明PETは別途） |
| **生ごみ** | 水気を切った食べ残し、果物の皮（骨・殻は除く） | 生ごみ専用袋またはRFID回収機 |
| **一般ごみ（可燃）** | ティッシュ、ウェットティッシュ、カップ麺容器、ゴム手袋、ティーバッグ | 指定ごみ袋（焼却用） |
| **一般ごみ（不燃）** | 割れガラス、陶器、骨、卵の殻、貝殻 | 不燃ごみ専用袋（埋立用） |
| **専用回収·無料回収** | 乾電池、蛍光灯、充電器、家電製品 | 専用回収箱または無料訪問回収(☎1599-0903) |
| **粗大·有害ごみ** | 家具、布団、スーツケース / 使用期限切れの薬 | 区庁申告ステッカー / 薬局回収箱 |
            """
        )
    else:
        st.markdown(
            """
| 구분 | 어떤 쓰레기인가요? | 버리는 곳(배출 경로) |
|---|---|---|
| **재활용품** | 씻을 수 있는 페트병·플라스틱·종이·종이팩·유리병·캔·비닐·스티로폼 | 종류별 재활용 수거함(투명 페트병 별도) |
| **음식물쓰레기** | 물기·이물질을 뺀 부드러운 음식 찌꺼기·과일껍질 | 음식물 전용봉투 또는 전용 수거용기(RFID) |
| **일반쓰레기(소각)** | 휴지, 물티슈, 컵라면 용기, 빨대, 고무장갑, 양파껍질, 티백 | 일반 종량제봉투(소각용) |
| **일반쓰레기(불연성)** | 깨진 유리, 유리컵, 거울, 사기그릇, 뼈다귀, 조개·달걀껍데기 | 불연성(매립용) 종량제봉투·마대 |
| **전용수거함·무상수거** | 폐건전지, 보조배터리, 폐형광등, 멀티탭, 충전기, 폐가전 | 전용 수거함 또는 무상방문수거(☎1599-0903) |
| **대형·유해폐기물** | 가구·이불·캐리어, 먹다 남은 폐의약품·폐페인트 | 구청 대형폐기물 신고 / 약국·주민센터 수거함 |
            """
        )


def render_sidebar(
    items: list[dict[str, str]],
    items_by_id: dict[str, dict[str, str]],
    translations: dict[str, dict[str, str]],
) -> None:
    """왼쪽 사이드바에 제목, 언어 선택, TOP 5, 최근 확인 품목, 접고 펴는 가이드 2개를 배치합니다."""
    with st.sidebar:
        # 이 selectbox의 session_state 값을 앱 전체에서 직접 사용합니다.
        st.selectbox(
            t("lang_label"),
            options=SUPPORTED_LANGUAGES,
            key="language",
        )
        st.header(t("sidebar_title"))

        st.divider()
        st.subheader(t("top5_title"))
        top_items = get_top_popular_items(items, items_by_id, limit=5)
        for idx, t_item in enumerate(top_items):
            t_name = get_localized_item_text(t_item, "item_name", translations)
            st.button(
                f"{idx + 1}. {t_name}",
                key=f"sidebar_top_{t_item['item_id']}",
                on_click=open_item_detail,
                args=(t_item["item_id"], ""),
                use_container_width=True,
            )

        st.divider()
        st.subheader(t("recent_title"))
        recent_ids = st.session_state.get("recent_item_ids", [])
        recent_items = [items_by_id[rid] for rid in recent_ids if rid in items_by_id]
        if recent_items:
            for r_item in recent_items:
                r_name = get_localized_item_text(r_item, "item_name", translations)
                st.button(
                    r_name,
                    key=f"sidebar_recent_{r_item['item_id']}",
                    on_click=open_item_detail,
                    args=(r_item["item_id"], ""),
                    use_container_width=True,
                )
        else:
            st.caption(t("recent_empty"))

        st.divider()
        with st.expander(t("principles_title"), expanded=False):
            lang = get_current_language()
            if lang == "English":
                st.write("1. **Empty:** Empty all contents completely.")
                st.write("2. **Rinse:** Rinse away food and oil.")
                st.write("3. **Separate:** Remove labels, caps, and other materials.")
                st.write("4. **Do Not Mix:** Place into designated bins.")
            elif lang == "中文":
                st.write("1. **清空:** 彻底倒空容器内容物。")
                st.write("2. **冲洗:** 用水冲洗掉食物残渣和油污。")
                st.write("3. **分离:** 撕掉标签，分离不同材质的瓶盖。")
                st.write("4. **勿混投:** 按类别投放到对应回收箱。")
            elif lang == "日本語":
                st.write("1. **空にする:** 中身をきれいに空にします。")
                st.write("2. **すすぐ:** 食べ物や油汚れを水ですすぎます。")
                st.write("3. **分ける:** ラベルやフタなど異なる素材を外します。")
                st.write("4. **混ぜない:** 種類別の回収ボックスに分けます。")
            else:
                st.write("1. **비우기:** 내용물을 깔끔히 비우기")
                st.write("2. **헹구기:** 음식물·기름기는 물로 헹구기")
                st.write("3. **분리하기:** 라벨·뚜껑 등 다른 재질 떼기")
                st.write("4. **섞지 않기:** 종류별 수거함에 나누어 넣기")

        with st.expander(t("why_title"), expanded=False):
            lang = get_current_language()
            if lang == "English":
                st.write(
                    "- **Recyclables:** Clean items without labels can be reborn as new materials.\n"
                    "- **General Waste:** Burnable waste goes into standard bags; glass/ceramics/bones go into non-burnable sacks.\n"
                    "- **Food Waste:** Processed into animal feed/compost, so hard bones, shells, and tea bags must be excluded."
                )
            elif lang == "中文":
                st.write(
                    "- **可回收物:** 洗净并撕掉标签才能重新加工成再生原料。\n"
                    "- **一般垃圾:** 区分可燃垃圾（标准袋）与不可燃的玻璃·陶瓷·骨头（填埋袋）。\n"
                    "- **厨余垃圾:** 会制成动物饲料或堆肥，因此骨头、硬壳、茶包不能混入。"
                )
            elif lang == "日本語":
                st.write(
                    "- **資源ごみ:** 汚れを落としラベルを剥がすことで新しい原料に再生できます。\n"
                    "- **一般ごみ:** 可燃ごみと不燃ごみ（ガラス・陶器・骨など）を分けて出します。\n"
                    "- **生ごみ:** 家畜の飼料や堆肥になるため、硬い骨・殻・ティーバッグは混ぜないでください。"
                )
            else:
                st.write(
                    "- **재활용품:** 깨끗이 비우고 라벨을 떼어야 새 제품 원료로 다시 태어날 수 있습니다.\n"
                    "- **일반쓰레기:** 불에 타는 쓰레기(종량제봉투)와 불에 타지 않는 유리·도자기·뼈(불연성 마대)를 구분합니다.\n"
                    "- **음식물쓰레기:** 동물의 사료나 퇴비로 쓰이므로 딱딱한 뼈·껍데기·씨앗·티백은 넣으면 안 됩니다."
                )

        st.divider()
        st.button(t("home_btn"), key="sidebar_home_btn", on_click=go_home, use_container_width=True)


# ==================== 3개 주요 화면 ====================

def render_home_view(
    items: list[dict[str, str]],
    items_by_name: dict[str, dict[str, str]],
    translations: dict[str, dict[str, str]],
) -> None:
    """[화면 1] 표지 배너 + 전체 검색창 + 대분류 선택 화면."""
    st.title(t("app_title"))
    st.info(t("home_banner", count=len(items)))

    input_col, clear_col = st.columns([5, 1])
    with input_col:
        user_query = st.text_input(
            t("search_label"),
            key="search_input",
            placeholder=t("search_placeholder"),
        )

    
    # AI 자연어 검색 영역
    # 사이드바에서 선택한 언어를 정규화해 AI 검색 UI에 적용합니다.
    lang = get_current_language()

    ai_ui = {
        "한국어": {
            "title": "🤖 AI에게 문장으로 물어보기",
            "label": "어떤 물건을 버리려고 하나요?",
            "placeholder": "예: 택배 상자 안에 있는 하얀 완충재는 어떻게 버려요?",
            "button": "AI로 품목 찾기",
            "empty": "질문을 입력해 주세요.",
            "spinner": "AI가 질문을 이해하고 있습니다...",
            "found": "찾은 품목: {}",
            "not_found": "일치하는 품목을 찾지 못했습니다. 품목명을 조금 더 구체적으로 입력해 주세요.",
        },
        "English": {
            "title": "🤖 Ask AI Using a Sentence",
            "label": "What item would you like to dispose of?",
            "placeholder": "e.g. How do I dispose of the white foam inside a delivery box?",
            "button": "Find Item with AI",
            "empty": "Please enter a question.",
            "spinner": "AI is understanding your question...",
            "found": "Item found: {}",
            "not_found": "No matching item was found. Please describe the item in more detail.",
        },
        "中文": {
            "title": "🤖 用句子向 AI 提问",
            "label": "您想丢弃什么物品？",
            "placeholder": "例如：快递箱里的白色泡沫缓冲材料应该怎么处理？",
            "button": "使用 AI 查找物品",
            "empty": "请输入问题。",
            "spinner": "AI 正在理解您的问题...",
            "found": "找到的物品：{}",
            "not_found": "未找到匹配的物品，请更详细地描述物品。",
        },
        "日本語": {
            "title": "🤖 AIに文章で質問する",
            "label": "どのような物を捨てたいですか？",
            "placeholder": "例：宅配箱の中にある白い緩衝材はどう捨てればいいですか？",
            "button": "AIで品目を検索",
            "empty": "質問を入力してください。",
            "spinner": "AIが質問を理解しています...",
            "found": "見つかった品目：{}",
            "not_found": "一致する品目が見つかりませんでした。もう少し詳しく入力してください。",
        },
    }

    ai_text = ai_ui.get(lang, ai_ui["한국어"])

    with st.expander(ai_text["title"]):
        ai_question = st.text_input(
            ai_text["label"],
            key="ai_question_input",
            placeholder=ai_text["placeholder"],
        )

        if st.button(
            ai_text["button"],
            key="ai_natural_search_btn",
            use_container_width=True,
        ):
            if not ai_question.strip():
                st.warning(ai_text["empty"])

            else:
                with st.spinner(ai_text["spinner"]):
                    ai_item = find_item_by_ai(
                        ai_question,
                        items,
                    )

                if ai_item:
                    st.success(
                        ai_text["found"].format(
                            get_localized_item_text(
                                ai_item,
                                "item_name",
                                translations,
                            )
                        )
                    )

                    render_item_detail_card(
                        ai_item,
                        items_by_name,
                        translations,
                        key_prefix="ai_natural",
                    )

                else:
                    st.info(ai_text["not_found"])


    with clear_col:
        st.write("")
        st.write("")
        st.button(
            t("clear_btn"),
            key="home_clear_btn",
            on_click=set_home_search,
            args=("",),
            use_container_width=True,
        )

    if user_query.strip():
        status, matched_items = search_waste_items(items, user_query, translations)
        if status == "exact" and len(matched_items) == 1:
            record_recent_item(matched_items[0]["item_id"])
            increment_search_count(matched_items[0]["item_id"])
            render_item_detail_card(matched_items[0], items_by_name, translations, key_prefix="home_exact")
        elif status in ("exact", "related"):
            st.success(t("found_msg", query=user_query, count=len(matched_items)))
            render_item_button_grid(matched_items[:15], key_prefix="home_search_btn", translations=translations)
            if len(matched_items) > 15:
                st.caption(t("more_results_note"))
            render_search_results_comparison(matched_items, translations)
        elif status == "typo":
            st.info(t("typo_msg", query=user_query))
            render_item_button_grid(matched_items, key_prefix="home_typo_btn", translations=translations)
            render_search_results_comparison(matched_items, translations)
            if st.button(t("ask_ai_btn"), key="ask_ai_btn_typo"):
                lang = get_current_language()
                with st.spinner(t("ai_spinner")):
                    try:
                        ai_answer = ask_ai_for_waste(user_query, lang)
                        st.info(ai_answer)
                        st.caption(t("ai_note"))
                    except Exception as error:
                        st.error(f"AI 호출 중 오류가 발생했습니다: {error}")
        elif status == "not_found":
            render_general_fallback_guide(user_query)
            if st.button(t("ask_ai_btn"), key="ask_ai_btn"):
                lang = get_current_language()
                with st.spinner(t("ai_spinner")):
                    try:
                        ai_answer = ask_ai_for_waste(user_query, lang)
                        st.info(ai_answer)
                        st.caption(t("ai_note"))
                    except Exception as error:
                        st.error(f"AI 호출 중 오류가 발생했습니다: {error}")

        st.divider()

    st.markdown(t("cat_section_title"))
    st.caption(t("cat_section_desc"))

    cat_counts: dict[str, int] = {}
    for item in items:
        cat = item.get("waste_category", "")
        cat_counts[cat] = cat_counts.get(cat, 0) + 1

    categories = list(CATEGORY_INFO.keys())
    for row_start in range(0, len(categories), 2):
        row_cats = categories[row_start : row_start + 2]
        cols = st.columns(2)
        for idx, cat in enumerate(row_cats):
            icon, desc = CATEGORY_INFO[cat]
            count = cat_counts.get(cat, 0)
            cat_label = translate_category(cat)
            cat_desc = translate_category_desc(cat, desc)
            with cols[idx]:
                st.button(
                    f"{icon} {cat_label} ({count})",
                    key=f"cat_btn_{cat}",
                    on_click=go_category,
                    args=(cat,),
                    use_container_width=True,
                )
                st.caption(cat_desc)


def render_category_view(
    items: list[dict[str, str]],
    translations: dict[str, dict[str, str]],
) -> None:
    """[화면 2] 선택한 대분류 안에서 소분류 필터·검색창·품목 버튼 목록을 보여줍니다."""
    cat = st.session_state.get("selected_category", "재활용품")
    icon, desc = CATEGORY_INFO.get(cat, ("📂", ""))

    st.button(t("back_home"), key="cat_back_home", on_click=go_home)
    st.title(f"{icon} {translate_category(cat)}")
    st.write(translate_category_desc(cat, desc))

    cat_items = [item for item in items if item.get("waste_category") == cat]

    cat_query = st.text_input(
        f"🔍 {translate_category(cat)}",
        key="category_search_input",
        placeholder=t("search_placeholder"),
    )

    sub_groups = ["전체"]
    for item in cat_items:
        sg = get_subgroup_name(item)
        if sg not in sub_groups:
            sub_groups.append(sg)

    if len(sub_groups) > 2:
        sg_cols = st.columns(min(len(sub_groups), 4))
        for idx, sg in enumerate(sub_groups):
            col = sg_cols[idx % len(sg_cols)]
            prefix = "✅ " if st.session_state.get("selected_sub_group") == sg else ""
            col.button(
                f"{prefix}{translate_subgroup(sg)}",
                key=f"sg_btn_{cat}_{sg}",
                on_click=set_subgroup,
                args=(sg,),
                use_container_width=True,
            )

    selected_sg = st.session_state.get("selected_sub_group", "전체")
    if selected_sg != "전체":
        filtered = [item for item in cat_items if get_subgroup_name(item) == selected_sg]
    else:
        filtered = cat_items

    if cat_query.strip():
        status, matched = search_waste_items(filtered, cat_query, translations)
        if status in ("exact", "related", "typo"):
            filtered = matched
        else:
            filtered = []

    st.divider()
    st.write(f"**{len(filtered)}**")

    if filtered:
        render_item_button_grid(filtered, key_prefix=f"cat_item_{cat}", translations=translations, from_category=cat)
        if cat_query.strip() and len(filtered) >= 2:
            render_search_results_comparison(filtered, translations)
    else:
        st.warning(t("not_found_msg", query=cat_query))


def render_detail_view(
    items_by_id: dict[str, dict[str, str]],
    items_by_name: dict[str, dict[str, str]],
    translations: dict[str, dict[str, str]],
) -> None:
    """[화면 3] 선택한 품목 1개의 상세 안내 화면."""
    item_id = st.session_state.get("selected_item_id", "")
    item = items_by_id.get(item_id)

    nav_col1, nav_col2 = st.columns(2)
    with nav_col1:
        st.button(t("back_home"), key="detail_back_home", on_click=go_home, use_container_width=True)
    with nav_col2:
        from_cat = st.session_state.get("selected_category", "")
        if from_cat:
            st.button(
                f"← {translate_category(from_cat)}",
                key="detail_back_cat",
                on_click=go_category,
                args=(from_cat,),
                use_container_width=True,
            )

    if not item:
        st.error(t("not_found_item_error"))
        return

    st.divider()
    render_item_detail_card(item, items_by_name, translations, key_prefix="detail_page")


def main() -> None:
    st.set_page_config(
        page_title="스마트 분리배출 도우미",
        page_icon="♻️",
        layout="centered",
    )

    init_session_state()

    csv_path = get_csv_path()
    try:
        items = load_waste_items(csv_path)
    except Exception as error:
        st.error(f"데이터를 불러오는 중 문제가 발생했습니다: {error}")
        st.stop()

    translations = load_translations(get_translations_path())
    items_by_id = {item["item_id"]: item for item in items}
    items_by_name = {item["item_name"]: item for item in items}

    render_sidebar(items, items_by_id, translations)

    mode = st.session_state.get("page_mode", "home")
    if mode == "category":
        render_category_view(items, translations)
    elif mode == "detail":
        render_detail_view(items_by_id, items_by_name, translations)
    else:
        render_home_view(items, items_by_name, translations)

    st.divider()
    st.caption(t("footer_note", count=len(items)))


if __name__ == "__main__":
    main()