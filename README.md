# 布丁助教

第一阶段重构将检索主链路改为“题目级 SQLite + FTS5”，保留现有 Streamlit 页面与 `python-docx` 导出能力。

## 本地运行

1. 安装依赖  
   `pip install -r requirements.txt`
2. 离线导入题库  
   `python scripts/import_questions.py --input-dir data --db-path question_bank.sqlite3 --rebuild-index`
3. 启动检索 API  
   `python shared_search_server.py`
4. 启动页面  
   `python -m streamlit run APP.py --server.headless true --server.port 8501`

## 搜索 API

- `GET /health`
- `GET /reindex`
- `GET /search?q=整式&page=1&page_size=20&subject=数学&grade=九年级`

## 部署

- 单台 VPS 即可，SQLite 文件保存在本地磁盘。
- 可将 `shared_search_server.py` 作为 FastAPI 服务运行在 `8765`，通过 Nginx 反向代理暴露公网。
- Streamlit 页面和 FastAPI 可在同一台服务器分别监听不同端口。

## 测试

`python -m unittest tests/test_question_bank.py`
