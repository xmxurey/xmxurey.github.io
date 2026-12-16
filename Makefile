include tools/versions.env

TOOLS_DIR ?= .tools
export TOOLS_DIR
PY := $(TOOLS_DIR)/py/bin/python
HUGO := $(TOOLS_DIR)/hugo/$(HUGO_VERSION)/hugo

.PHONY: tools check build test verify-pins serve preview clean new

tools:
	sh scripts/fetch_tools.sh

new:
	python3 scripts/new_post.py "$(SECTION)" "$(SLUG)"

check:
	python3 scripts/check_site.py source

build:
	sh scripts/build.sh

test:
	$(PY) -m unittest discover -s tests -t . -v

verify-pins:
	$(PY) -m tests.online_action_pins

serve:
	$(HUGO) server -D

preview: build
	python3 -m http.server -d public 1313

clean:
	rm -rf public public.next resources/_gen
