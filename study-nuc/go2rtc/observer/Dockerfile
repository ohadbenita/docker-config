FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir openvino==2025.4.0 pillow==12.2.0 av==16.1.0 numpy==2.2.6
RUN python -c "import urllib.request; urllib.request.urlretrieve('https://huggingface.co/Masamsa/3d-print-failure-mobilevit-xxs/resolve/5d37bb86abb584f1ff69ecb8f86ca609a3ce85ef/model.onnx','model.onnx')" \
    && echo "6416a94903810842313614260ba6d6800edb284e4c080970cc395b917891debb  model.onnx" | sha256sum -c -
COPY observer.py layers.py .
CMD ["python","-u","observer.py"]
