def opening_request(text):
    return text.strip().rstrip("。！？!?").strip() in {
        "开始吧","开始","我准备好了","准备好了","出发","出发吧","启程","动身","走吧"}
