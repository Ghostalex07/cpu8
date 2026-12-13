PYTHON ?= python3
LINK = ../../tools/link.py
ISS = ../../tools/iss.py
BUILD = build

.PHONY: all run clean

all: $(BUILD)/app.hex

$(BUILD)/app.hex: main.asm math.asm
	@mkdir -p $(BUILD)
	$(PYTHON) $(LINK) main.asm math.asm -o $@ --map $(BUILD)/app.map
	@sed -n '1,20p' $(BUILD)/app.map

run: $(BUILD)/app.hex
	$(PYTHON) $(ISS) $(BUILD)/app.hex

clean:
	rm -rf $(BUILD)
