# Pasang runtime Python + perintah bantu 'gh0st-ai' + skill Pi.

install_app_runtime() {
  _src="$SCRIPT_DIR"
  if [ ! -d "$_src/integrations" ] || [ ! -d "$_src/config" ]; then
    warn "$_src/integrations atau config tidak ada; runtime CLI dilewati."
    return 0
  fi

  install -d -m 755 -o root -g root "$APP_DIR"
  for _part in config integrations skills; do
    if [ -d "$_src/$_part" ]; then
      rm -rf "$APP_DIR/$_part"
      cp -R "$_src/$_part" "$APP_DIR/$_part"
    fi
  done
  find "$APP_DIR" -name '__pycache__' -type d -prune -exec rm -rf {} \; 2>/dev/null || true
  chown -R root:root "$APP_DIR" 2>/dev/null || true
  chmod -R u=rwX,go=rX "$APP_DIR" 2>/dev/null || true

  # State user: log pemakaian router, PID/log MCP. Dimiliki user biasa
  # (bukan root) supaya CLI tidak perlu root untuk routing/MCP.
  if [ -n "$REAL_USER" ] && [ "$REAL_USER" != root ]; then
    _grp=$(id -gn "$REAL_USER" 2>/dev/null || echo "$REAL_USER")
    install -d -o "$REAL_USER" -g "$_grp" -m 750 "$GH0ST_ROOT/state"
    install -d -m 755 "$GH0ST_ROOT/state/mcp"
    chown "$REAL_USER:$_grp" "$GH0ST_ROOT/state/mcp"
  else
    install -d -m 755 "$GH0ST_ROOT/state"
  fi

  info "runtime gh0st-pi -> $APP_DIR"
  return 0
}

install_skills() {
  if [ -z "$REAL_USER" ] || [ "$REAL_USER" = root ] || [ -z "$REAL_HOME" ]; then
    return 0
  fi
  if [ ! -d "$SCRIPT_DIR/skills" ]; then
    return 0
  fi

  _target="$REAL_HOME/.pi/agent/skills/gh0st-pi"
  _grp=$(id -gn "$REAL_USER" 2>/dev/null || echo "$REAL_USER")
  run_as "$REAL_USER" "$REAL_HOME" mkdir -p "$_target"
  for _skill in "$SCRIPT_DIR/skills"/*/SKILL.md; do
    [ -f "$_skill" ] || continue
    _name=$(basename "$(dirname "$_skill")")
    run_as "$REAL_USER" "$REAL_HOME" mkdir -p "$_target/$_name"
    run_as "$REAL_USER" "$REAL_HOME" cp "$_skill" "$_target/$_name/SKILL.md"
  done
  chown -R "$REAL_USER:$_grp" "$_target" 2>/dev/null || true
  info "skill Pi terpasang di $_target"
  return 0
}

# Pasang perintah bantu 'gh0st-ai' (template di bin/, path diisi saat pasang)
install_helpers() {
  install_app_runtime

  _src="$SCRIPT_DIR/bin/gh0st-ai"
  if [ ! -f "$_src" ]; then
    warn "$_src tidak ada; perintah 'gh0st-ai' dilewati."
    return 0
  fi

  mkdir -p "$BIN_DIR"
  _tmp=$(mktemp)
  sed -e "s|@APP_DIR@|$APP_DIR|g" \
      -e "s|@GH0ST_ROOT@|$GH0ST_ROOT|g" \
      -e "s|@SV@|$SV|g" \
      -e "s|@LOGDIR@|$SVLOG_DIR|g" \
      -e "s|@HEX_PORT@|$HEX_PORT|g" "$_src" > "$_tmp"
  install -m 755 -o root -g root "$_tmp" "$BIN_DIR/gh0st-ai"
  rm -f "$_tmp"
  info "perintah bantu: $BIN_DIR/gh0st-ai  (status | doctor | model | routing | mcp | browser | service | logs)"

  install_skills
  return 0
}

# Sinkronkan MCP aktif (default: hexstrike) ke konfigurasi Pi milik user.
configure_pi_mcp() {
  if [ "$GH0ST_SYNC_PI_MCP" != "1" ]; then
    info "Sinkronisasi MCP ke Pi dilewati (GH0ST_SYNC_PI_MCP=0)"
    return 0
  fi
  if [ -z "$REAL_USER" ] || [ "$REAL_USER" = root ] || [ -z "$REAL_HOME" ]; then
    return 0
  fi
  if [ ! -d "$APP_DIR/integrations" ]; then
    return 0
  fi

  info "Sinkronkan MCP aktif ke konfigurasi Pi..."
  if run_as "$REAL_USER" "$REAL_HOME" env \
      HOME="$REAL_HOME" \
      GH0ST_APP_DIR="$APP_DIR" \
      GH0ST_ROOT="$GH0ST_ROOT" \
      GH0ST_STATE="$GH0ST_ROOT/state" \
      HEX_DIR="$HEX_DIR" \
      HEX_ENV="$HEX_ENV" \
      HEX_PORT="$HEX_PORT" \
      BIN_DIR="$BIN_DIR" \
      PYTHONPATH="$APP_DIR" \
      python3 -m integrations.cli mcp sync; then
    info "MCP Pi tersinkron (cek: pi mcp list)"
  else
    warn "Sinkronisasi MCP ke Pi belum berhasil; jalankan manual sebagai user: gh0st-ai mcp sync"
  fi
  return 0
}

# Daftarkan shared Task Router sebagai provider OpenAI-compatible di Pi.
configure_pi_routing() {
  if [ "$GH0ST_SYNC_PI_ROUTING" != "1" ]; then
    info "Sinkronisasi routing ke Pi dilewati (GH0ST_SYNC_PI_ROUTING=0)"
    return 0
  fi
  if [ -z "$REAL_USER" ] || [ "$REAL_USER" = root ] || [ -z "$REAL_HOME" ]; then
    return 0
  fi
  if [ ! -d "$APP_DIR/integrations" ]; then
    return 0
  fi

  info "Daftarkan gh0st-router ke konfigurasi Pi (default: gh0st-router/gh0st-auto)..."
  if run_as "$REAL_USER" "$REAL_HOME" env \
      HOME="$REAL_HOME" \
      GH0ST_APP_DIR="$APP_DIR" \
      GH0ST_CONFIG_DIR="$APP_DIR/config" \
      GH0ST_ROOT="$GH0ST_ROOT" \
      GH0ST_STATE="$GH0ST_ROOT/state" \
      GH0ST_ROUTER_PORT="$ROUTER_PORT" \
      GH0ST_ROUTER_ENDPOINT="http://127.0.0.1:$ROUTER_PORT/v1" \
      PI_TELEMETRY=0 \
      PI_OFFLINE=1 \
      PYTHONPATH="$APP_DIR" \
      python3 -m integrations.cli routing pi-sync; then
    info "Pi router terdaftar: gh0st-router/gh0st-auto -> http://127.0.0.1:$ROUTER_PORT/v1"
  else
    warn "Sinkronisasi router ke Pi belum berhasil; jalankan manual sebagai user: gh0st-ai routing pi-sync"
  fi
  return 0
}
