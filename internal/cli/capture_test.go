package cli

import (
	"bytes"
	"encoding/json"
	"log/slog"
	"strings"
	"testing"

	"mjcap/internal/capture"
	"mjcap/internal/decode"
	"mjcap/internal/liqi"
)

func TestObservationLogsKeepRawPrivate(t *testing.T) {
	var out bytes.Buffer
	log := slog.New(slog.NewTextHandler(&out, &slog.HandlerOptions{Level: slog.LevelDebug}))
	callback := nameLogger(log, nil, nil, true)
	callback(capture.Event{Seq: 1, Kind: "http_response", URL: "https://example.invalid/?token=private-token", Error: "private-player-name", BodyStatus: "body_unavailable"})
	callback(capture.Event{Seq: 2, Kind: "websocket", PayloadHex: "deadbeef", Error: "private-player-name"})
	for _, secret := range []string{"private-token", "private-player-name", "deadbeef", "https://"} {
		if strings.Contains(out.String(), secret) {
			t.Fatalf("private data logged: %s", secret)
		}
	}
	if !strings.Contains(out.String(), "seq=1") {
		t.Fatal("private event reference missing")
	}
}

func TestCaptureBindingMismatch(t *testing.T) {
	// A non-nil name inspector requests binding validation. No decoding needed.
	n := new(decode.Names)
	meta := &liqi.Metadata{GameVersion: "one", ResourceVersion: "a", SHA256: "first"}
	details, err := json.Marshal(struct {
		Liqi *liqi.Metadata `json:"liqi"`
	}{meta})
	if err != nil {
		t.Fatal(err)
	}
	e := capture.Event{Kind: "capture_context", Details: details}
	if err := checkCaptureBinding(e, n, meta); err != nil {
		t.Fatal(err)
	}
	if err := checkCaptureBinding(e, n, &liqi.Metadata{GameVersion: "two", ResourceVersion: "b", SHA256: "second"}); err == nil {
		t.Fatal("different capture version accepted")
	}
}

func TestReplayTabSelection(t *testing.T) {
	const id = "260101-01234567-0000-1111-2222-333333333333"
	const origin = "https://game.mahjongsoul.com"
	const link = origin + "/?paipu=" + id + "_a123"
	tabs := []capture.Target{
		{ID: "other", Type: "page", URL: origin + "/?paipu=other"},
		{ID: "worker", Type: "worker", URL: link},
		{ID: "wrong", Type: "page", URL: strings.Replace(link, ".com", ".com.invalid", 1)},
		{ID: "ambiguous", Type: "page", URL: link + "&paipu=other"},
		{ID: "match", Type: "page", URL: link, WebSocketDebuggerURL: "ws://127.0.0.1:9222/devtools/page/match"},
	}
	matches := matchingReplayTabs(tabs, id)
	selected, err := capture.SelectTarget(matches, "", "game.mahjongsoul.com", "http://127.0.0.1:9222", false)
	if err != nil || selected.ID != "match" || selected.URL != origin+"/" {
		t.Fatalf("matching tab was not selected and sanitized: %v", err)
	}
	matches = matchingReplayTabs(append(tabs, tabs[4]), id)
	if _, err := capture.SelectTarget(matches, "", "game.mahjongsoul.com", "http://127.0.0.1:9222", false); err == nil {
		t.Fatal("multiple matching tabs were accepted")
	}
	if _, code := parseCaptureFlags([]string{"--replay-id", id + "_a123"}, &bytes.Buffer{}); code != 2 {
		t.Fatal("account suffix allowed in CLI flags")
	}
}
