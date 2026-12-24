"""Start the API independently of compute workers."""
import uvicorn

if __name__ == '__main__':
    uvicorn.run('yolo_api:app', host='0.0.0.0', port=8000, log_level='info', ws_max_size=8*1024**2, ws_max_queue=1)
