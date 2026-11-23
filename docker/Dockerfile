FROM ubuntu:24.04
RUN apt-get update && apt-get install -y sysbench && rm -rf /var/lib/apt/lists/*
ENTRYPOINT ["sysbench"]
