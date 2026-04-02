# 布丁助教

当前版本已经完成一轮“小范围试用前”整理，适合部署到单台 Linux VPS 进行少量用户试用。

项目当前采用双进程运行：

- `Streamlit` 页面：用户访问页面、搜索、勾选、导出
- `FastAPI` 检索接口：提供题库检索能力

底层数据使用本地 `SQLite`，题库导入通过离线脚本完成。

## 目录说明

- `APP.py`
  - Streamlit 页面入口
- `shared_search_server.py`
  - FastAPI / uvicorn 启动入口
- `scripts/import_questions.py`
  - 离线导入题库脚本
- `question_bank.sqlite3`
  - SQLite 题库文件
- `data/`
  - 原始资料目录，仅用于离线导入
- `deploy/systemd/`
  - Linux systemd 示例服务文件
- `deploy/nginx/`
  - nginx 反向代理示例配置

## 本地运行

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 离线导入题库

首次导入或题库有更新时执行：

```bash
python scripts/import_questions.py --input-dir data --db-path question_bank.sqlite3 --rebuild-index
```

如果只是增量导入，可以不带 `--rebuild-index`：

```bash
python scripts/import_questions.py --input-dir data --db-path question_bank.sqlite3
```

### 3. 启动 API

```bash
python shared_search_server.py
```

默认监听：

- `0.0.0.0:8765`

### 4. 启动页面

```bash
python -m streamlit run APP.py --server.headless true --server.port 8501
```

默认访问：

- `http://127.0.0.1:8501`

## 环境变量

可参考 [.env.example](c:/Users/周宏伟/Desktop/布丁助教/.env.example)：

- `PUDDING_QUESTION_DB`
  - SQLite 文件路径
- `PUDDING_SHARED_SEARCH_URL`
  - 页面访问的 API 地址
- `PUDDING_API_HOST`
  - API 监听地址
- `PUDDING_API_PORT`
  - API 监听端口

建议在 Linux 部署时使用绝对路径，例如：

```env
PUDDING_QUESTION_DB=/opt/pudding-assistant/question_bank.sqlite3
PUDDING_SHARED_SEARCH_URL=http://127.0.0.1:8765
PUDDING_API_HOST=127.0.0.1
PUDDING_API_PORT=8765
```

## Linux VPS 最小部署方案

以下方案适合单台 Ubuntu / Debian 类 VPS。

### 1. 服务器准备

安装系统依赖：

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip nginx
```

创建部署目录：

```bash
sudo mkdir -p /opt/pudding-assistant
sudo chown -R $USER:$USER /opt/pudding-assistant
```

把项目代码上传到：

```text
/opt/pudding-assistant
```

### 2. 创建虚拟环境并安装依赖

```bash
cd /opt/pudding-assistant
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### 3. 配置环境变量

复制环境示例：

```bash
cp .env.example .env
```

建议把 `.env` 改成：

```env
PUDDING_QUESTION_DB=/opt/pudding-assistant/question_bank.sqlite3
PUDDING_SHARED_SEARCH_URL=http://127.0.0.1:8765
PUDDING_API_HOST=127.0.0.1
PUDDING_API_PORT=8765
```

### 4. 导入题库

把资料放入：

```text
/opt/pudding-assistant/data
```

然后执行：

```bash
cd /opt/pudding-assistant
source .venv/bin/activate
python scripts/import_questions.py --input-dir data --db-path /opt/pudding-assistant/question_bank.sqlite3 --rebuild-index
```

注意：

- 导入脚本是离线执行的
- 不建议把文档导入放到线上请求链路里
- 资料有更新时，再手动执行一次导入即可

### 5. 启动服务

#### API

```bash
cd /opt/pudding-assistant
source .venv/bin/activate
export $(grep -v '^#' .env | xargs)
python shared_search_server.py
```

#### 页面

```bash
cd /opt/pudding-assistant
source .venv/bin/activate
export $(grep -v '^#' .env | xargs)
python -m streamlit run APP.py --server.headless true --server.address 127.0.0.1 --server.port 8501
```

## 推荐的线上结构

推荐监听方式：

- Streamlit：`127.0.0.1:8501`
- FastAPI：`127.0.0.1:8765`
- nginx：`80 / 443`

推荐目录：

- 代码目录：`/opt/pudding-assistant`
- SQLite 文件：`/opt/pudding-assistant/question_bank.sqlite3`
- 原始资料：`/opt/pudding-assistant/data`
- 日志目录：`/opt/pudding-assistant/logs`

这样做的好处：

- 避免相对路径在 systemd 下失效
- 页面和 API 都走本机回环地址
- SQLite 文件位置固定，便于备份

## systemd 常驻运行

项目里已提供示例文件：

- [pudding-api.service](c:/Users/周宏伟/Desktop/布丁助教/deploy/systemd/pudding-api.service)
- [pudding-web.service](c:/Users/周宏伟/Desktop/布丁助教/deploy/systemd/pudding-web.service)

Linux VPS 上安装示例：

```bash
sudo cp deploy/systemd/pudding-api.service /etc/systemd/system/
sudo cp deploy/systemd/pudding-web.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable pudding-api
sudo systemctl enable pudding-web
sudo systemctl start pudding-api
sudo systemctl start pudding-web
```

查看状态：

```bash
sudo systemctl status pudding-api
sudo systemctl status pudding-web
```

查看日志：

```bash
journalctl -u pudding-api -f
journalctl -u pudding-web -f
```

## nginx 反向代理

建议使用 nginx。

原因：

- 用户只访问一个公网域名
- Streamlit 和 API 都隐藏在本机端口后面
- 后续接 HTTPS 更方便

示例配置见：

- [pudding-assistant.conf](c:/Users/周宏伟/Desktop/布丁助教/deploy/nginx/pudding-assistant.conf)

最小安装方式：

```bash
sudo cp deploy/nginx/pudding-assistant.conf /etc/nginx/sites-available/pudding-assistant.conf
sudo ln -s /etc/nginx/sites-available/pudding-assistant.conf /etc/nginx/sites-enabled/pudding-assistant.conf
sudo nginx -t
sudo systemctl reload nginx
```

## 端口建议

建议开放：

- `80`
- `443`

不建议直接开放：

- `8501`
- `8765`

原因：

- `8501 / 8765` 应尽量只给 nginx 本机访问
- 这样安全性和可控性更高

## 本地与 Linux 命令速查

### 本地导入

```bash
python scripts/import_questions.py --input-dir data --db-path question_bank.sqlite3 --rebuild-index
```

### 本地启动 API

```bash
python shared_search_server.py
```

### 本地启动页面

```bash
python -m streamlit run APP.py --server.headless true --server.port 8501
```

### Linux 从零部署命令

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip nginx
sudo mkdir -p /opt/pudding-assistant
sudo chown -R $USER:$USER /opt/pudding-assistant
cd /opt/pudding-assistant
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
python scripts/import_questions.py --input-dir data --db-path /opt/pudding-assistant/question_bank.sqlite3 --rebuild-index
```

## 风险点和注意事项

- SQLite 适合当前“小范围试用”，不适合高并发多人同时写入
- 导入脚本应离线执行，不要挂到在线请求里
- `data/` 原始资料体积可能较大，VPS 需要预留磁盘空间
- Streamlit 刷新时会重新执行脚本，环境变量和绝对路径一定要稳定
- 目前页面和 API 是双进程部署，不是单进程一体化服务
- 如果以后用户增多，再考虑把页面层和检索层进一步拆分

## 测试

```bash
python -m unittest tests.test_question_bank
```
