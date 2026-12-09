#!/usr/bin/env bash
# 2026-12-09: «Вэбсайт болгох судалгаа» 3.3 L — route тест (0-р хэсгийн 6-р шалгуур).
# nginx-ээр дамжуулж бүх замыг curl хийж, хуваалцсан route-ийн бодлогын кодтой тулгана.
# Хариуны биеийг хэвлэхгүй (зөвхөн код ба толгой), учир нь хариултад сургуулийн мэдээлэл байна.
#
# Хэрэглээ:
#   BASE=https://<дэд домэйн> ./check_routes.sh
#   BASE=... KNOWLEDGE=0 ./check_routes.sh           мэдлэгийн мод хаалттай бол
#   BASE=... VOICE=1 LISTEN=1 ./check_routes.sh       2-р шатад
#   BASE=... PUBLIC_IP=<VPS IP> ./check_routes.sh     8780 гаднаас хаалттай эсэх (0-р хэсгийн 7)
#   BASE=... RATE_TEST=1 ./check_routes.sh            429 JSON-оор ирж байгаа эсэх (хязгаарыг түр идэнэ)
# Гарах код: 0 = бүгд таарсан, 1 = нэг нь ч таараагүй.

set -u
BASE="${BASE:?BASE=https://<дэд домэйн> гэж өгнө үү}"
BASE="${BASE%/}"
KNOWLEDGE="${KNOWLEDGE:-1}"
VOICE="${VOICE:-0}"
LISTEN="${LISTEN:-0}"
PUBLIC_IP="${PUBLIC_IP:-}"
RATE_TEST="${RATE_TEST:-0}"

# nginx-ийн өөрийн 404 бие (docs/deploy/errors/404.json); апп-ын 404-өөс ялгахад хэрэглэнэ.
NGINX_404='Ийм хуудас алга.'

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
FAILS=0
PASSES=0

pass() { PASSES=$((PASSES + 1)); printf 'OK    %s\n' "$1"; }
fail() { FAILS=$((FAILS + 1)); printf 'АЛДАА %s\n' "$1"; }

# request METHOD PATH [JSON-BODY] -> код stdout-д, бие $TMP/body, толгой $TMP/head
request() {
    local method="$1" path="$2" body="${3-}"
    local args=(-sS -o "$TMP/body" -D "$TMP/head" -w '%{http_code}' --max-time 130 -X "$method")
    if [ "$method" = "POST" ]; then
        # Хөтөч өөрийн хуудаснаас POST хийхэд Origin илгээдэг; апп үүнийг шалгана.
        [ -n "$body" ] || body='{}'
        args+=(-H "Origin: $BASE" -H 'Content-Type: application/json' --data-binary "$body")
    elif [ "$method" = "HEAD" ]; then
        # -X HEAD-ээр curl биеийг хүлээж гацдаг тул -I.
        args=(-sS -o "$TMP/body" -D "$TMP/head" -w '%{http_code}' --max-time 30 -I)
    fi
    # Холбогдож чадахгүй бол curl өөрөө 000 хэвлэнэ.
    curl "${args[@]}" "$BASE$path" 2>/dev/null || true
}

is_json() { grep -qi '^content-type:.*application/json' "$TMP/head"; }

# expect METHOD PATH WANT [BODY]
#   WANT: тоо (200, 404, 413 ...), «open» = 404 биш ба 000 биш (апп хүрсэн),
#         «app404» = 404 боловч nginx-ийн биш (апп өөрөө хариулсан).
expect() {
    local method="$1" path="$2" want="$3" body="${4-}" got
    got="$(request "$method" "$path" "$body")"
    local label="$method $path -> $got (хүлээсэн $want)"
    case "$want" in
        open)
            if [ "$got" != "404" ] && [ "$got" != "000" ] && [ "$got" != "502" ]; then pass "$label"; else fail "$label"; fi ;;
        app404)
            if [ "$got" = "404" ] && ! grep -qF "$NGINX_404" "$TMP/body"; then pass "$label"; else fail "$label"; fi ;;
        *)
            if [ "$got" = "$want" ]; then pass "$label"; else fail "$label"; return; fi
            # 4xx/5xx бүр JSON байх ёстой: хуудасны api() JSON-оор уншдаг (3.4-10).
            if [ "${want:0:1}" != "2" ] && ! is_json; then fail "$label: JSON биш"; fi ;;
    esac
}

echo "== 1-р шат: үргэлж нээлттэй =="
expect GET  /                        200
expect GET  /app.js                  200
expect GET  /api/status              200
expect POST /api/route               200 '{"query": "Сургалтын алба хаана байдаг вэ?"}'
expect POST /api/conversation/reset  200 '{"clarification_ids": []}'

echo "== Мэдлэгийн мод (KNOWLEDGE=$KNOWLEDGE) =="
if [ "$KNOWLEDGE" = "1" ]; then expect GET /api/knowledge 200; else expect GET /api/knowledge 404; fi

echo "== Буруу арга, буруу зам: 404 =="
expect POST /api/status              404
expect GET  /api/route               404
# 2026-12-09: апп HEAD дэмждэггүй тул nginx зөвхөн GET-ийг дамжуулна.
expect HEAD /                        404
expect GET  /index.html              404
expect GET  /_e/404.json             404
expect GET  /no-such-page            404
expect GET  /api/no-such-route       404

echo "== Хэзээ ч нийтэд нээхгүй: 404 =="
expect POST /api/voice/gemini/configure 404
expect POST /api/voice/gemini/clear     404
expect GET  /api/dataset/staff          404
expect GET  /api/teacher-media/x        404

echo "== Микрофон (VOICE=$VOICE) =="
if [ "$VOICE" = "1" ]; then
    expect GET  /api/voice/gemini/session 200
    # Токен, бичлэггүй тул апп татгалзана (403/400/415) — гол нь 404 биш байх.
    expect POST /api/voice/transcribe     open
else
    expect GET  /api/voice/gemini/session 404
    expect POST /api/voice/transcribe     404
fi

# 2026-12-09: апп /api/voice/reset-ийг микрофон эсвэл «Сонсох»-ын аль нэг асаалттай үед нээдэг
# (хуудас өөрийн бичлэг, хариултын дууг устгадаг; chat_server.public_allows).
if [ "$VOICE" = "1" ] || [ "$LISTEN" = "1" ]; then
    expect POST /api/voice/reset          200 '{"ids": []}'
else
    expect POST /api/voice/reset          404 '{"ids": []}'
fi

echo "== «Сонсох» (LISTEN=$LISTEN) =="
if [ "$LISTEN" = "1" ]; then
    expect POST /api/voice/speak          open
    expect GET  /api/voice/audio/no_such_audio app404
else
    expect POST /api/voice/speak          404
    expect GET  /api/voice/audio/no_such_audio 404
fi

echo "== Биеийн хэмжээ: 413 JSON =="
BIG="$(head -c 9000 /dev/zero | tr '\0' 'a')"
expect POST /api/route 413 "{\"query\": \"$BIG\"}"

echo "== Толгой =="
request GET / >/dev/null
if grep -qi '^x-frame-options: *deny' "$TMP/head"; then pass "X-Frame-Options DENY"; else fail "X-Frame-Options алга"; fi
if grep -qi '^content-security-policy:' "$TMP/head"; then pass "CSP апп-аас ирсэн"; else fail "CSP алга"; fi
if grep -qi '^server:.*[0-9]' "$TMP/head" || grep -qi '^server:.*python' "$TMP/head"; then
    fail "Server толгой хувилбар харуулж байна"
else
    pass "Server толгойд хувилбар алга"
fi
if [ "$VOICE" = "1" ]; then
    if grep -qi '^permissions-policy:.*microphone=(self)' "$TMP/head"; then pass "Permissions-Policy microphone=(self)"; else fail "Permissions-Policy: microphone=(self) биш"; fi
else
    if grep -qi '^permissions-policy:.*microphone=()' "$TMP/head"; then pass "Permissions-Policy microphone=()"; else fail "Permissions-Policy: микрофон хаагдаагүй"; fi
fi
case "$BASE" in
    https://*)
        if grep -qi '^strict-transport-security:' "$TMP/head"; then pass "HSTS байна"; else fail "HSTS алга"; fi ;;
    *) echo "(HSTS-ийг шалгаагүй: BASE https биш)" ;;
esac

if [ -n "$PUBLIC_IP" ]; then
    echo "== Гаднаас хаалттай порт (PUBLIC_IP=$PUBLIC_IP) =="
    if curl -sS --max-time 5 -o /dev/null "http://$PUBLIC_IP:8780/" 2>/dev/null; then
        fail "8780 гаднаас нээлттэй"
    else
        pass "8780 гаднаас хаалттай"
    fi
    # Танихгүй Host (IP-ээр шууд) -> default_server 444, curl хоосон хариу авна.
    code="$(curl -sS --max-time 5 -o /dev/null -w '%{http_code}' "http://$PUBLIC_IP/" 2>/dev/null || true)"
    if [ "$code" = "000" ] || [ -z "$code" ]; then pass "IP-ээр шууд орвол хариугүй"; else fail "IP-ээр шууд орвол $code"; fi
    # 2026-12-09: https://<IP> -> ssl_reject_handshake, TLS холболт тогтохгүй.
    code="$(curl -sSk --max-time 5 -o /dev/null -w '%{http_code}' "https://$PUBLIC_IP/" 2>/dev/null || true)"
    if [ "$code" = "000" ] || [ -z "$code" ]; then pass "https IP-ээр шууд орвол татгалзсан"; else fail "https IP-ээр шууд орвол $code"; fi
fi

if [ "$RATE_TEST" = "1" ]; then
    echo "== Хурдны хязгаар: 429 JSON =="
    got429=0
    for _ in $(seq 1 120); do
        code="$(request GET /api/status)"
        if [ "$code" = "429" ]; then got429=1; break; fi
    done
    if [ "$got429" = "1" ] && is_json; then pass "429 JSON-оор ирсэн"; else fail "429 ирээгүй эсвэл JSON биш"; fi
fi

echo
echo "Таарсан: $PASSES, таараагүй: $FAILS"
echo "Гараар үлдсэн: /api/route-ийн 125 с timeout, бодит утсаар HTTPS, 502-ийн JSON (апп-ыг түр зогсоож)."
[ "$FAILS" -eq 0 ]
