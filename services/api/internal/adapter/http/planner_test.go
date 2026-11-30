package httpadapter_test

import (
	"context"
	"fmt"
	"log/slog"
	"net/http"
	"slices"
	"strings"
	"testing"
	"time"

	httpadapter "github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/adapter/http"
	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/domain"
	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/usecase"
)

const conversationUUID = "C0FFEE00-0000-4000-8000-000000000001"

// plannerStub stands for SendPlannerMessage.
type plannerStub struct {
	in    usecase.SendPlannerMessageInput
	calls int
	view  usecase.PlannerReplyView
	err   error
}

func (s *plannerStub) Execute(_ context.Context, in usecase.SendPlannerMessageInput) (usecase.PlannerReplyView, error) {
	s.calls++
	s.in = in
	return s.view, s.err
}

func newPlannerEnv(t *testing.T, stub *plannerStub) *apiEnv {
	t.Helper()
	e := newAPIEnv(t)
	logger := slog.New(slog.NewTextHandler(e.logs, nil))
	e.handler = httpadapter.NewRouter(httpadapter.RouterDeps{
		Logger:             logger,
		Liveness:           usecase.CheckLiveness{},
		Startup:            fakeProbe{report: up},
		Readiness:          fakeReadiness{report: up},
		ProbeTimeout:       time.Second,
		CORSAllowedOrigins: []string{allowedOrigin},
		Authenticator:      fakeAuthenticator{db: e.db},
		Groups:             []httpadapter.RouteGroup{httpadapter.NewPlannerHandler(logger, stub)},
	})
	return e
}

func plannerBody(conversation string, extra string) string {
	return `{"conversation_id": ` + conversation + `, "text": "Quando aplico?", "context": {"farm_id": "` + farmA1 +
		`", "field_ids": ["` + terrainFieldID + `"], "product_kind": "fungicide"` + extra + `}}`
}

func TestSendPlannerMessage(t *testing.T) {
	createdAt := time.Date(2026, 11, 22, 9, 0, 0, 0, time.FixedZone("BRT", -3*3600))
	stub := &plannerStub{view: usecase.PlannerReplyView{
		ConversationID: "c0ffee00-0000-4000-8000-000000000001", MessageID: "m-1", Text: "Amanhã cedo.", CreatedAt: createdAt,
		Consulted: []usecase.ConsultedSource{{Kind: "weather", Title: "Previsão do tempo", Detail: "Open-Meteo"}},
	}}
	e := newPlannerEnv(t, stub)

	got := e.call(operatorAID, http.MethodPost, "/planner/messages", plannerBody(`"`+conversationUUID+`"`, ""))
	if got.status != http.StatusOK {
		t.Fatalf("status %d: %s", got.status, got.raw)
	}
	sameJSON(t, got.raw, `{
		"conversation_id": "c0ffee00-0000-4000-8000-000000000001",
		"message": {"id": "m-1", "text": "Amanhã cedo.", "created_at": "2026-11-22T12:00:00Z"},
		"consulted": [{"kind": "weather", "title": "Previsão do tempo", "detail": "Open-Meteo"}],
		"plan": null, "suggestions": []}`)
	in := stub.in
	if in.Actor.UserID != operatorAID || in.ConversationID != strings.ToLower(conversationUUID) || in.Text != "Quando aplico?" ||
		in.FarmID != farmA1 || !slices.Equal(in.FieldIDs, []domain.FieldID{terrainFieldID}) || in.ProductKind == nil || *in.ProductKind != "fungicide" {
		t.Errorf("input = %+v", in)
	}
	if got.header.Get("Cache-Control") != "no-store" {
		t.Errorf("Cache-Control = %q", got.header.Get("Cache-Control"))
	}

	if got := e.call(operatorAID, http.MethodPost, "/planner/messages", plannerBody("null", "")); got.status != http.StatusOK || stub.in.ConversationID != "" {
		t.Errorf("first message: status %d, conversation %q", got.status, stub.in.ConversationID)
	}
}

func TestSendPlannerMessageRejectsMalformedInput(t *testing.T) {
	tests := []struct {
		name  string
		body  string
		field string
	}{
		{"conversation id is not a uuid", plannerBody(`"abc"`, ""), "conversation_id"},
		{"farm id is not a uuid", `{"conversation_id": null, "text": "oi", "context": {"farm_id": "x", "field_ids": ["` + terrainFieldID + `"], "product_kind": null}}`, "context.farm_id"},
		{"field id is not a uuid", `{"conversation_id": null, "text": "oi", "context": {"farm_id": "` + farmA1 + `", "field_ids": ["` + terrainFieldID + `", "x"], "product_kind": null}}`, "context.field_ids.1"},
		{"without context", `{"conversation_id": null, "text": "oi"}`, "context"},
		{"unknown key", plannerBody("null", `, "season": "2026/27"`), "season"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			stub := &plannerStub{}
			e := newPlannerEnv(t, stub)
			got := e.call(operatorAID, http.MethodPost, "/planner/messages", tt.body)
			if got.status != http.StatusUnprocessableEntity || got.errorCode(t) != "validation_failed" || !slices.Contains(got.errorFields(t), tt.field) {
				t.Fatalf("status %d, fields %v: %s", got.status, got.errorFields(t), got.raw)
			}
			if stub.calls != 0 {
				t.Error("the use case must not run")
			}
		})
	}
}

func TestSendPlannerMessageErrors(t *testing.T) {
	tests := []struct {
		name       string
		err        error
		wantStatus int
		wantCode   string
	}{
		{"without planner.use", fmt.Errorf("%w: requires planner.use", usecase.ErrForbidden), http.StatusForbidden, "forbidden"},
		{"farm of another company", fmt.Errorf("find farm: %w", usecase.ErrNotFound), http.StatusNotFound, "not_found"},
		{"farm outside the scope", fmt.Errorf("planner farm: %w", usecase.ErrOutOfScope), http.StatusForbidden, "out_of_scope"},
		{"field of another farm", domain.Invalid("context.field_ids", "talhão não pertence à fazenda"), http.StatusUnprocessableEntity, "validation_failed"},
		{"agent unavailable", fmt.Errorf("planner agent: %w: timeout", usecase.ErrAgentUnavailable), http.StatusBadGateway, "agent_unavailable"},
		{"weather unavailable", fmt.Errorf("planner agent: %w", usecase.ErrWeatherUnavailable), http.StatusBadGateway, "weather_unavailable"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			e := newPlannerEnv(t, &plannerStub{err: tt.err})
			got := e.call(operatorAID, http.MethodPost, "/planner/messages", plannerBody("null", ""))
			if got.status != tt.wantStatus || got.errorCode(t) != tt.wantCode {
				t.Errorf("status %d %q, want %d %q: %s", got.status, got.errorCode(t), tt.wantStatus, tt.wantCode, got.raw)
			}
		})
	}
}

func TestSendPlannerMessageRequiresAuthentication(t *testing.T) {
	e := newPlannerEnv(t, &plannerStub{})
	if got := e.call("", http.MethodPost, "/planner/messages", plannerBody("null", "")); got.status != http.StatusUnauthorized {
		t.Errorf("anonymous: status %d", got.status)
	}
}
