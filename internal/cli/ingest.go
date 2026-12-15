package cli

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"io"
	"log/slog"
	"path/filepath"
	"time"
)

// captureRunner is the capture invocation ingest depends on. Production
// passes runCaptureWith; tests pass a recorder to observe the exact argv
// without any shared mutable state between test runs.
type captureRunner func(ctx context.Context, args []string, stderr io.Writer, logger *slog.Logger) int

// runIngest is the thin production entry; the body takes its capture
// dependency as an argument.
func runIngest(ctx context.Context, args []string, stderr io.Writer) int {
	return runIngestWith(ctx, args, stderr, runCaptureWith)
}

// runIngestWith chains the existing observe-only capture with offline decode
// and store: attach, let the user open replays + MAKA manually, Ctrl-C,
// decode. It adds no protocol knowledge of its own.
func runIngestWith(ctx context.Context, args []string, stderr io.Writer, runner captureRunner) int {
	fs := flag.NewFlagSet("ingest", flag.ContinueOnError)
	fs.SetOutput(stderr)
	endpoint := fs.String("endpoint", "http://127.0.0.1:9222", "existing Chrome debug endpoint")
	replayID := fs.String("replay-id", "", "wait for the matching existing Mahjong Soul share tab")
	meta := fs.String("liqi-meta", "", "exact liqi binding metadata (default: the single file under .cache/mjcap/liqi/)")
	profile := fs.String("protocol", "", "CONFIRMED envelope profile (default: the single file under .cache/mjcap/protocol/)")
	gamesDir := fs.String("games-dir", filepath.Join("data", "games"), "private directory that stores decoded games")
	duration := fs.Duration("duration", 0, "stop capturing after this duration; 0 waits for Ctrl-C")
	plain := fs.Bool("plain", false, "structured text logs instead of the friendly progress view")
	reuseLogin := fs.Bool("reuse-login", true, "when this scan has no login, resolve the self seat from an earlier capture's login response (ids stay in memory, never stored or logged)")
	httpBodies := fs.Bool("http-bodies", false, "also request selected HTTP response bodies like the capture subcommand; the record and MAKA arrive over WebSocket, so ingest skips bodies by default")
	if err := fs.Parse(args); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return 0
		}
		return 2
	}
	if fs.NArg() != 0 {
		fmt.Fprintln(stderr, "Usage: mjcap ingest [--endpoint URL] [--liqi-meta FILE --protocol FILE] [--games-dir DIR] [--duration D] [--plain]")
		return 2
	}
	logger := slog.New(slog.NewTextHandler(stderr, nil))
	var ui *friendly
	if !*plain {
		ui = &friendly{w: stderr}
		logger = slog.New(friendlyHandler{ui})
		fmt.Fprintln(stderr, "mjcap ingest — 雀魂 牌譜スキャン")
		fmt.Fprintln(stderr, "--------------------------------")
	}
	metaPath, err := resolveEvidencePath(*meta, filepath.Join(".cache", "mjcap", "liqi", "*.meta.json"), "--liqi-meta", "run `mjcap fetch-proto --cache-dir .cache/mjcap/liqi` first")
	if err != nil {
		logger.Error("resolve liqi metadata", "error", err)
		return 2
	}
	profilePath, err := resolveEvidencePath(*profile, filepath.Join(".cache", "mjcap", "protocol", "*.json"), "--protocol", "a measured envelope profile is required (docs/phase1-capture.md)")
	if err != nil {
		logger.Error("resolve protocol profile", "error", err)
		return 2
	}
	capturePath := filepath.Join("data", "captures", "capture-"+time.Now().UTC().Format("20060102T150405.000000000Z")+".jsonl")
	logger.Info("ingest: capturing; open the replays and their MAKA views now, then press Ctrl-C", "capture", capturePath)
	var inner *slog.Logger
	if ui != nil {
		inner = logger
	}
	captureArgs := ingestCaptureArgs(*endpoint, capturePath, metaPath, profilePath, *duration, ui != nil, *httpBodies)
	if *replayID != "" {
		captureArgs = append(captureArgs, "--replay-id", *replayID)
	}
	if code := runner(ctx, captureArgs, stderr, inner); code != 0 {
		return code
	}
	logger.Info("ingest: decoding capture", "capture", capturePath)
	decodeArgs := []string{"--liqi-meta", metaPath, "--protocol", profilePath, "--games-dir", *gamesDir}
	if *reuseLogin {
		decodeArgs = append(decodeArgs, "--login-from-captures", filepath.Join("data", "captures"))
	}
	code := runDecodeWith(append(decodeArgs, capturePath), stderr, inner)
	if ui != nil && code == 0 {
		fmt.Fprintln(stderr, "--------------------------------")
		fmt.Fprintf(stderr, "完了: 牌譜 %d 件を保存しました\n", ui.storedGames())
	}
	return code
}

// ingestCaptureArgs builds the capture invocation. --http-bodies is always
// passed explicitly (never inherited from capture's own default, regardless
// of --plain), and the friendly view adds --log-names so "received a
// record/MAKA report" lines can be shown (message names only, no payloads).
func ingestCaptureArgs(endpoint, capturePath, metaPath, profilePath string, duration time.Duration, friendly, httpBodies bool) []string {
	args := []string{"--endpoint", endpoint, "--out", capturePath, "--liqi-meta", metaPath, "--protocol", profilePath, fmt.Sprintf("--http-bodies=%t", httpBodies)}
	if duration > 0 {
		args = append(args, "--duration", duration.String())
	}
	if friendly {
		args = append(args, "--log-names")
	}
	return args
}

// resolveEvidencePath returns the explicit path, or the unique glob match.
// Zero or multiple matches are explicit errors: evidence files are never
// picked by guesswork.
func resolveEvidencePath(explicit, glob, flagName, hint string) (string, error) {
	if explicit != "" {
		return explicit, nil
	}
	matches, err := filepath.Glob(glob)
	if err != nil {
		return "", err
	}
	switch len(matches) {
	case 1:
		return matches[0], nil
	case 0:
		return "", fmt.Errorf("no file matches %s; %s or pass %s", glob, hint, flagName)
	default:
		return "", fmt.Errorf("%d files match %s; pass %s explicitly", len(matches), glob, flagName)
	}
}
