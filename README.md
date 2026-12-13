# soccer-app

自分専用のサッカーデータアプリ（Streamlit）。

## データの出典
- 今シーズンの試合・順位：football-data.org
- 選手の詳細データ：API-Football
- 日本語名：Wikidata
- フィジカルデータ（data/）：SkillCorner Open Data（MIT License） https://github.com/SkillCorner/opendata
  - data/tracking/*.json は tools/build_tracking.py で位置データから計算したもの
