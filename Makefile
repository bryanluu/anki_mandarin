# Set up the lesson apps on this computer. Run `make` to list the targets.
#
# Works from any clone, from any directory (`make -C path/to/anki_mandarin install`): every path comes
# from where this Makefile is, never from where you are. (A path with spaces isn't supported: make
# splits words on spaces.)

REPO := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))
PYTHON ?= $(shell command -v python3)
UNITS_DIR ?= $(HOME)/.config/systemd/user
BACKUPS ?= $(HOME)/Backups/anki_mandarin
SERVICES := anki-mandarin-bot anki-mandarin-web
TOKEN := $(HOME)/.config/anki_mandarin/telegram.json
PORT := 8770
TAILNET_PORT := 10000

.PHONY: help install deps web units services tailnet check test backup uninstall

help: ## list the targets
	@grep -E '^[a-z]+:.*## ' $(REPO)/Makefile | awk -F':.*## ' '{printf "  make %-9s %s\n", $$1, $$2}'

install: deps web services ## everything for this computer (not the tailnet: `make tailnet`)
	@echo
	@echo "Installed. Next: make check (what's still missing), and make tailnet to reach it from your devices."

deps: ## the Python packages, for this user
	$(PYTHON) -m pip install --user -r $(REPO)/requirements.txt

web: ## build the web page (again after it changes)
	cd $(REPO)/web && npm ci && npm run build

# The service files in scripts/study/ are templates. Older installs linked to them, so a link is
# removed first: writing through it would change the repo's own file.
units: ## write the services for this clone into ~/.config/systemd/user (no restart)
	@mkdir -p $(UNITS_DIR)
	@# If stow made the folder a link into the dotfiles (it does when only one package has it), these
	@# files would land in that repo. Any Git repository is the wrong place, so stop there.
	@if top=$$(git -C "$(UNITS_DIR)" rev-parse --show-toplevel 2>/dev/null); then \
	  echo "$(UNITS_DIR) is inside the Git repository $$top (a stow link?): not writing the services there."; exit 1; \
	fi
	@for s in $(SERVICES); do \
	  dest="$(UNITS_DIR)/$$s.service"; \
	  if [ -L "$$dest" ]; then unlink "$$dest"; fi; \
	  sed -e 's|@REPO@|$(REPO)|g' -e 's|@PYTHON@|$(PYTHON)|g' "$(REPO)/scripts/study/$$s.service" > "$$dest"; \
	  echo "  wrote $$dest"; \
	done

# reenable, not enable: it also moves an old install's boot link from the repo to the written file.
services: units ## install, enable and (re)start the bot and the web server
	systemctl --user daemon-reload
	@# Without linger, user services stop when you log out and don't start after a reboot.
	@[ "$$(loginctl show-user "$$USER" -p Linger --value 2>/dev/null)" = yes ] || loginctl enable-linger "$$USER"
	systemctl --user reenable anki-mandarin-web
	systemctl --user restart anki-mandarin-web
	@if [ -f "$(TOKEN)" ]; then \
	  systemctl --user reenable anki-mandarin-bot && systemctl --user restart anki-mandarin-bot; \
	else \
	  echo "  The bot isn't started: no Telegram token yet (see scripts/study/README.md, 'From your phone')."; \
	fi

tailnet: ## put the web app on your tailnet (https, port 10000; not on the internet)
	tailscale serve --bg --https=$(TAILNET_PORT) $(PORT)

check: ## what is set up and what is missing (changes nothing)
	@$(PYTHON) $(REPO)/scripts/check_setup.py

test: ## the Python tests and the web app's checks
	@cd $(REPO) && fail=0; for t in tests/test_*.py; do $(PYTHON) "$$t" > /dev/null || { echo "FAILED: $$t"; fail=1; }; done; \
	  [ $$fail = 0 ] && echo "Python tests passed"
	cd $(REPO)/web && npm test && npm run lint && npm run typecheck

# data/ isn't in Git: the study logs, progress and lesson material exist only on this computer.
backup: ## save data/ to ~/Backups/anki_mandarin/data-DATE.tar.gz
	@mkdir -p $(BACKUPS)
	@out="$(BACKUPS)/data-$$(date +%Y-%m-%d-%H%M).tar.gz"; \
	  tar -czf "$$out" -C $(REPO) --exclude=data/tmp_pages --exclude=data/lesson.lock data && \
	  echo "Saved $$out ($$(du -h "$$out" | cut -f1))"

uninstall: ## stop and remove the services, and the tailnet entry on port 10000 only
	-systemctl --user disable --now $(SERVICES)
	@for s in $(SERVICES); do f="$(UNITS_DIR)/$$s.service"; [ -e "$$f" ] && unlink "$$f"; done; true
	systemctl --user daemon-reload
	-tailscale serve --https=$(TAILNET_PORT) off
