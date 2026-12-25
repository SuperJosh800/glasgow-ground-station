# SatDump (command-line only) for the Raspberry Pi 4 ground station.
# Build:  cd docker && sudo docker build -t satdump .
# Test:   sudo docker run --rm -it --device /dev/bus/usb satdump rtl_test -t
# Each RUN is its own step so Docker caches it: a failed or stopped build
# restarts from the step that failed, not from the beginning.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y git build-essential cmake g++ pkgconf \
    libfftw3-dev libpng-dev libtiff-dev libjemalloc-dev libcurl4-openssl-dev \
    libvolk-dev libnng-dev libzstd-dev libarmadillo-dev librtlsdr-dev libomp-dev \
    ocl-icd-opencl-dev rtl-sdr

RUN git clone --depth 1 https://github.com/SatDump/SatDump.git /src

# Added after the first build failed with "Could NOT find SQLite3"
RUN apt-get update && apt-get install -y libsqlite3-dev libusb-1.0-0-dev libjpeg-dev

RUN cd /src && mkdir build && cd build \
 && cmake -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr -DBUILD_GUI=OFF .. \
 && make -j4 && make install

WORKDIR /data
