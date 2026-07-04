.PHONY: install deps start-wechat start-bridge clean

install: deps
	@echo "✅ All dependencies installed"

deps:
	sudo apt install -y xvfb at-spi2-core xdotool python3-gi python3-pip python3-aiohttp
	pip3 install -r requirements.txt

start-wechat:
	bash scripts/start-wechat.sh

start-bridge:
	python3 -m src.main

clean:
	rm -rf __pycache__ src/__pycache__ src/*/__pycache__
