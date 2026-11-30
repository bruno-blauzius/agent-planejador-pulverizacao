package agentclient_test

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/adapter/agentclient"
	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/domain"
	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/usecase"
)

const (
	token          = "s3cr3t-internal-token"
	conversationID = "c0ffee00-0000-4000-8000-000000000001"
)

func newClient(t *testing.T, server *httptest.Server, timeout time.Duration) *agentclient.Client {
	t.Helper()
	client, err := agentclient.NewClient(agentclient.Config{BaseURL: server.URL + "/", Token: token, Timeout: timeout, MaxBytes: 4096}, server.Client())
	if err != nil {
		t.Fatal(err)
	}
	return client
}

func sampleMessage() usecase.PlannerAgentMessage {
	block, slope := "B1", 12.5
	kind := "fungicide"
	day := time.Date(2026, 11, 22, 0, 0, 0, 0, time.FixedZone("BRT", -3*3600))
	return usecase.PlannerAgentMessage{
		UserID: "u-1", Text: "Quando aplico?", ProductKind: &kind,
		Fields: []usecase.PlannerFieldSnapshot{{
			Field: domain.Field{
				ID: "f-1", FarmID: "farm-1", Name: "Talhão 1", Block: &block,
				Crop: domain.Crop{Code: "soy", Name: "Soja"},
			},
			FarmName: "Santa Rita", AreaHa: 55.25, Location: domain.GeoPoint{Lat: -24.9, Lng: -53.4},
			Trafficability: []domain.TrafficabilityDay{{
				Date: day, SoilState: domain.SoilMoist,
				Methods: []domain.MethodEligibility{
					{Method: domain.MethodTractorBoom, Verdict: domain.VerdictAttention, Reasons: []domain.EligibilityReason{domain.ReasonSoilMoist}, AreaAboveLimitPct: &slope},
					{Method: domain.MethodDrone, Verdict: domain.VerdictApt, Reasons: []domain.EligibilityReason{}},
				},
			}},
		}},
	}
}

func TestSendMessageSendsTheSnapshotAndReadsTheReply(t *testing.T) {
	var gotPath, gotAuth, gotType string
	var gotBody map[string]any
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		gotPath, gotAuth, gotType = r.URL.Path, r.Header.Get("Authorization"), r.Header.Get("Content-Type")
		raw, _ := io.ReadAll(r.Body)
		if err := json.Unmarshal(raw, &gotBody); err != nil {
			t.Errorf("body is not JSON: %s", raw)
		}
		_, _ = w.Write([]byte(`{"message": {"text": "Amanhã cedo."}, "consulted": [
			{"kind": "weather", "title": "Previsão do tempo", "detail": "Open-Meteo"},
			{"kind": "horoscope", "title": "?", "detail": "?"}]}`))
	}))
	defer server.Close()

	reply, err := newClient(t, server, time.Second).SendMessage(context.Background(), conversationID, sampleMessage())
	if err != nil {
		t.Fatalf("SendMessage: %v", err)
	}
	if gotPath != "/v1/conversations/"+conversationID+"/messages" || gotAuth != "Bearer "+token || gotType != "application/json" {
		t.Errorf("request = %s %q %q", gotPath, gotAuth, gotType)
	}
	want := `{"user_id": "u-1", "text": "Quando aplico?", "product_kind": "fungicide", "fields": [{
		"id": "f-1", "farm_id": "farm-1", "farm_name": "Santa Rita", "name": "Talhão 1", "block": "B1", "variety": null,
		"crop": {"code": "soy", "name": "Soja"}, "area_ha": "55.25", "latitude": -24.9, "longitude": -53.4,
		"last_application": null,
		"trafficability": [{"date": "2026-11-22", "soil_state": "moist", "methods": [
			{"method": "tractor_boom", "verdict": "attention", "reasons": ["soil_moist"], "area_above_limit_pct": 12.5},
			{"method": "drone", "verdict": "apt", "reasons": [], "area_above_limit_pct": null}]}]}]}`
	var wantBody map[string]any
	if err := json.Unmarshal([]byte(want), &wantBody); err != nil {
		t.Fatal(err)
	}
	gotJSON, _ := json.Marshal(gotBody)
	wantJSON, _ := json.Marshal(wantBody)
	if string(gotJSON) != string(wantJSON) {
		t.Errorf("body\n got %s\nwant %s", gotJSON, wantJSON)
	}
	if reply.Text != "Amanhã cedo." || len(reply.Consulted) != 1 || reply.Consulted[0] != (usecase.ConsultedSource{Kind: "weather", Title: "Previsão do tempo", Detail: "Open-Meteo"}) {
		t.Errorf("reply = %+v (unknown kinds are left out)", reply)
	}
}

func TestSendMessageSendsEmptyListsAndNulls(t *testing.T) {
	var raw []byte
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		raw, _ = io.ReadAll(r.Body)
		_, _ = w.Write([]byte(`{"message": {"text": "ok"}, "consulted": []}`))
	}))
	defer server.Close()
	message := sampleMessage()
	message.ProductKind = nil
	message.Fields[0].Trafficability = nil

	if _, err := newClient(t, server, time.Second).SendMessage(context.Background(), conversationID, message); err != nil {
		t.Fatalf("SendMessage: %v", err)
	}
	for _, want := range []string{`"product_kind":null`, `"trafficability":[]`, `"last_application":null`} {
		if !strings.Contains(string(raw), want) {
			t.Errorf("body %s does not contain %s", raw, want)
		}
	}
}

func TestSendMessageFailures(t *testing.T) {
	tests := []struct {
		name    string
		handler http.HandlerFunc
		timeout time.Duration
		want    error
	}{
		{"502 weather unavailable", func(w http.ResponseWriter, _ *http.Request) {
			w.WriteHeader(http.StatusBadGateway)
			_, _ = w.Write([]byte(`{"code": "weather_unavailable", "detail": "weather forecast unavailable"}`))
		}, time.Second, usecase.ErrWeatherUnavailable},
		{"502 agent unavailable", func(w http.ResponseWriter, _ *http.Request) {
			w.WriteHeader(http.StatusBadGateway)
			_, _ = w.Write([]byte(`{"code": "agent_unavailable", "detail": "planner agent unavailable"}`))
		}, time.Second, usecase.ErrAgentUnavailable},
		{"502 without a body", func(w http.ResponseWriter, _ *http.Request) {
			w.WriteHeader(http.StatusBadGateway)
		}, time.Second, usecase.ErrAgentUnavailable},
		{"401 wrong token", func(w http.ResponseWriter, _ *http.Request) {
			w.WriteHeader(http.StatusUnauthorized)
		}, time.Second, usecase.ErrAgentUnavailable},
		{"422 body refused", func(w http.ResponseWriter, _ *http.Request) {
			w.WriteHeader(http.StatusUnprocessableEntity)
		}, time.Second, usecase.ErrAgentUnavailable},
		{"redirect", func(w http.ResponseWriter, r *http.Request) {
			http.Redirect(w, r, "http://elsewhere.test/", http.StatusFound)
		}, time.Second, usecase.ErrAgentUnavailable},
		{"malformed json", func(w http.ResponseWriter, _ *http.Request) {
			_, _ = w.Write([]byte(`{"message": `))
		}, time.Second, usecase.ErrAgentUnavailable},
		{"answer without text", func(w http.ResponseWriter, _ *http.Request) {
			_, _ = w.Write([]byte(`{"message": {"text": "  "}, "consulted": []}`))
		}, time.Second, usecase.ErrAgentUnavailable},
		{"answer too large", func(w http.ResponseWriter, _ *http.Request) {
			_, _ = w.Write([]byte(`{"message": {"text": "` + strings.Repeat("a", 5000) + `"}, "consulted": []}`))
		}, time.Second, usecase.ErrAgentUnavailable},
		{"timeout", func(w http.ResponseWriter, r *http.Request) {
			// Reading the body lets the server notice when the client gives up.
			_, _ = io.Copy(io.Discard, r.Body)
			<-r.Context().Done()
		}, 50 * time.Millisecond, usecase.ErrAgentUnavailable},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			server := httptest.NewServer(tt.handler)
			defer server.Close()
			client, err := agentclient.NewClient(agentclient.Config{BaseURL: server.URL, Token: token, Timeout: tt.timeout, MaxBytes: 4096}, nil)
			if err != nil {
				t.Fatal(err)
			}
			_, err = client.SendMessage(context.Background(), conversationID, sampleMessage())
			if !errors.Is(err, tt.want) {
				t.Fatalf("error = %v, want %v", err, tt.want)
			}
			if strings.Contains(err.Error(), token) {
				t.Errorf("error %q leaks the token", err)
			}
		})
	}
}

func TestSendMessageWhenTheAgentIsDown(t *testing.T) {
	server := httptest.NewServer(http.NotFoundHandler())
	url := server.URL
	server.Close()
	client, err := agentclient.NewClient(agentclient.Config{BaseURL: url, Token: token}, nil)
	if err != nil {
		t.Fatal(err)
	}
	_, err = client.SendMessage(context.Background(), conversationID, sampleMessage())
	if !errors.Is(err, usecase.ErrAgentUnavailable) || strings.Contains(err.Error(), token) {
		t.Fatalf("error = %v", err)
	}
}

func TestNewClientRequiresURLAndToken(t *testing.T) {
	for _, cfg := range []agentclient.Config{{BaseURL: "", Token: token}, {BaseURL: "http://spray-planner:8000", Token: ""}} {
		if _, err := agentclient.NewClient(cfg, nil); err == nil {
			t.Errorf("NewClient(%+v) accepted an incomplete config", agentclient.Config{BaseURL: cfg.BaseURL})
		}
	}
}

func TestDisabledAgentIsUnavailable(t *testing.T) {
	_, err := agentclient.Disabled{}.SendMessage(context.Background(), conversationID, sampleMessage())
	if !errors.Is(err, usecase.ErrAgentUnavailable) {
		t.Fatalf("error = %v", err)
	}
}
