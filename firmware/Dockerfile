FROM docker.io/zmkfirmware/zmk-build-arm:stable

WORKDIR /app

COPY config/west.yml config/west.yml

RUN west init -l config
RUN west update --fetch-opt=--filter=tree:0
RUN west zephyr-export

COPY bin/build.sh ./

CMD ["./build.sh"]
