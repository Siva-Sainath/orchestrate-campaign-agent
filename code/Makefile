export PYTHONPATH := evaluation:core:agent:.

# make monitor ARCH=pipeline    (runs in the background, result in synthetic_data/eval/)
monitor:
	nohup uv run python evaluation/monitor.py $(ARCH) > ../synthetic_data/eval/monitor_$(ARCH).log 2>&1 &
