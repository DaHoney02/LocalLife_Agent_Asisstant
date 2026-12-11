# Human-in-the-Loop LangGraph

该项目使用嵌入Python FastAPI后端的一个真实的HITL工作流，该项目具有一个React前端。

## 架构概述

- **Backend:** 运行LangGraph智能体的Python FastAPI服务器。
- **Frontend:** React应用程序，用于与代理交互(发送消息，在请求时提供输入，查看结果)。
- 建议将前端和后端放在一个目录中，便于管理。

## 通过本项目收获

- 了解如何在真实的后端应用程序中嵌入LangGraph。
- 了解如何实现暂停人工输入并以编程方式恢复的HITL工作流。
- 了解如何将Python后端连接到现代的React前端。


## 如何运行

1. **后端服务:**  
   - **Important:** 从`backend`目录运行所有后端命令。
   - 新建虚拟环境，并安装Python依赖项 (已提供 `requirements.txt`).
   - 运行FastAPI服务器，在控制台执行:
     ```sh
     uvicorn app.main:app
     ```
   - 也可直接运行main.py
   - 项目中使用的是阿里云百炼的大模型，API-KEY请自行申请并添加到系统环境变量中，访问大模型的URL可在.env文件中修改或增加。
   - 如需使用其他大模型，请自行修改配置文件和代码文件

2. **前端页面:**  
   - **Important:** 请先安装Node.js，中文网站下载地址：https://nodejs.org/zh-cn/download。 本课程使用的版本是node-v22.18.0，如没有选择更高版本试试
   - 在`frontend`目录(即hitl_demo\frontend)下使用控制台运行安装前端依赖项
     ```sh
     npm install 
     ```
   - 安装前端依赖项，视乎网络情况，大概1分钟左右。
   - 在`frontend`目录下使用控制台执行，启动前端服务:
     ```sh
     npm start
     ```

3. **用法:**  
   - 浏览器中访问 [http://localhost:3000](http://localhost:3000) 打开前端。
   - 前端将通过[http://localhost:8000](http://localhost:8000)与后端通信。

4. **测试用例:**  
   - 你好
   - 我想实现Python的三三乘法表。
   - 改成Java的吧
   - 最后点击“批准”按钮即可