DOCKER := $(shell { command -v podman || command -v docker; })
TIMESTAMP := $(shell date -u +"%Y%m%d%H%M")
COMMIT := $(shell git rev-parse --short HEAD 2>/dev/null || echo xxxxxx)
IMAGE := odyssey-zmk
ifeq ($(shell uname),Darwin)
SELINUX1 :=
SELINUX2 :=
else
SELINUX1 := :z
SELINUX2 := ,z
endif

# make             the five standard firmware files -> ../bin/firmware/odyssey-*.uf2
# make left        only one: left, right, reset, oled_left, oled_right, or oled for both display files
# make variants    the display turned: left flipped, left and right portrait, right portrait and flipped
# build/ gets a dated copy of each file, and the settings it was built with.
.PHONY: all left right reset oled oled_left oled_right variants image clean_firmware clean_image clean

MEMORY := 6g
BIN := $(abspath $(CURDIR)/../bin/firmware)

all: TARGETS := left right reset oled_left oled_right
left: TARGETS := left
right: TARGETS := right
reset: TARGETS := reset
oled: TARGETS := oled_left oled_right
oled_left: TARGETS := oled_left
oled_right: TARGETS := oled_right
variants: TARGETS := oled_left_flip oled_left_portrait oled_right_portrait oled_right_portrait_flip

all left right reset oled oled_left oled_right variants: image
	mkdir -p build $(BIN)
	cp config/version.dtsi build/version.dtsi.bak
	bin/get_version_local.sh odyssey > /dev/null
	$(DOCKER) run --rm --name $(IMAGE) --memory=$(MEMORY) --memory-swap=$(MEMORY) \
		-v $(CURDIR)/build:/app/firmware$(SELINUX1) \
		-v $(BIN):/app/bin$(SELINUX1) \
		-v $(CURDIR)/config:/app/config:ro$(SELINUX2) \
		-v $(CURDIR)/bin/build.sh:/app/build.sh:ro$(SELINUX2) \
		-e TIMESTAMP=$(TIMESTAMP) \
		-e COMMIT=$(COMMIT) \
		-e BIN=/app/bin \
		-e TARGETS="$(TARGETS)" \
		$(IMAGE); \
	status=$$?; mv build/version.dtsi.bak config/version.dtsi; exit $$status

image:
	@test -n "$(DOCKER)" || { echo "Docker or Podman not found" >&2; exit 1; }
	$(DOCKER) build --memory=$(MEMORY) --memory-swap=$(MEMORY) --tag $(IMAGE) --file Dockerfile .

clean_firmware:
	rm -f build/*.uf2 build/*.config build/*.dts $(BIN)/*.uf2

clean_image:
	$(DOCKER) image rm $(IMAGE)

clean: clean_firmware clean_image
