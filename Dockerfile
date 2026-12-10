FROM python:3.11-slim
WORKDIR /station
ENV PYTHONPATH=/station/src PYTHONDONTWRITEBYTECODE=1
COPY . .
EXPOSE 8090
CMD ["python3", "-m", "crossload", "--state", "/persist/station.json", "serve", "--bind", "0.0.0.0"]
