package usecase_test

import (
	"fmt"
	"log/slog"
	"strings"
	"testing"

	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/domain"
	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/usecase"
	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/usecase/fakes"
)

// plannerEnv is the conditions world (farm-a1 with fields 1 and 2) plus a
// fake agent. Field 1 has clay soil and a fresh gauge (known verdicts); field
// 2 has no soil profile, so the soil of today is unknown.
type plannerEnv struct {
	*conditionsEnv
	agent *fakes.PlannerAgent
	logs  *syncBuffer
}

func newPlannerEnv(t *testing.T) *plannerEnv {
	t.Helper()
	e := &plannerEnv{
		conditionsEnv: newConditionsEnv(t),
		agent: &fakes.PlannerAgent{Reply: usecase.PlannerAgentReply{
			Text:      "Amanhã cedo é a melhor janela.",
			Consulted: []usecase.ConsultedSource{{Kind: "weather", Title: "Previsão do tempo", Detail: "Open-Meteo"}},
		}},
		logs: &syncBuffer{},
	}
	e.clayWithGauge(t, 1)
	e.seedReady(e.f1, 2)
	e.weather.Report = e.dryWeather(0.41, 0)
	return e
}

func (e *plannerEnv) send() *usecase.SendPlannerMessage {
	return usecase.NewSendPlannerMessage(usecase.SendPlannerMessageDeps{
		Farms: e.reg, Fields: e.reg, Measurer: e.reg,
		Trafficability: usecase.NewTrafficabilityEvaluator(usecase.GetFieldTrafficabilityDeps{
			Fields: e.conditions, Gauges: e.conditions, Thresholds: e.conditions, Terrain: e.terrain,
			Weather: e.weather, Clock: e.clock, TerrainRules: e.rules, Settings: e.settings,
		}),
		Agent: e.agent, Clock: e.clock, IDs: e.ids,
		Log: slog.New(slog.NewJSONHandler(e.logs, nil)),
	})
}

func (e *plannerEnv) input(actor domain.Principal) usecase.SendPlannerMessageInput {
	fungicide := "fungicide"
	return usecase.SendPlannerMessageInput{
		Actor: actor, Text: "Quando aplico fungicida?", FarmID: "farm-a1",
		FieldIDs: []domain.FieldID{e.f1, e.f2}, ProductKind: &fungicide,
	}
}

func TestSendPlannerMessageBuildsTheSnapshot(t *testing.T) {
	e := newPlannerEnv(t)
	idsBefore := e.ids.NewID()

	view, err := e.send().Execute(ctx(), e.input(e.asAdminA()))
	assertNoError(t, err)

	if len(e.agent.Messages) != 1 {
		t.Fatalf("agent calls = %d", len(e.agent.Messages))
	}
	// The ids continue the sequence: first the conversation, then the message.
	var n int
	if _, err := fmt.Sscanf(idsBefore, "id-%d", &n); err != nil {
		t.Fatal(err)
	}
	wantConversation, wantMessage := fmt.Sprintf("id-%d", n+1), fmt.Sprintf("id-%d", n+2)
	if view.ConversationID != wantConversation || e.agent.ConversationIDs[0] != wantConversation || view.MessageID != wantMessage {
		t.Errorf("conversation = %s (agent %s), message = %s; want %s and %s", view.ConversationID, e.agent.ConversationIDs[0], view.MessageID, wantConversation, wantMessage)
	}
	if view.Text != "Amanhã cedo é a melhor janela." || len(view.Consulted) != 1 || view.Consulted[0].Kind != "weather" || !view.CreatedAt.Equal(e.clock.T) {
		t.Errorf("view = %+v", view)
	}

	message := e.agent.Messages[0]
	if message.UserID != e.adminA.ID || message.Text != "Quando aplico fungicida?" || message.ProductKind == nil || *message.ProductKind != "fungicide" {
		t.Errorf("message = %+v", message)
	}
	if len(message.Fields) != 2 || message.Fields[0].Field.ID != e.f1 || message.Fields[1].Field.ID != e.f2 {
		t.Fatalf("fields = %+v", message.Fields)
	}
	first := message.Fields[0]
	corner := rect(1, 1, 3, 3)[0][0]
	if first.FarmName != "Santa Rita" || first.AreaHa <= 0 || first.Field.Crop.Code != "coffee_arabica" ||
		first.Location != (domain.GeoPoint{Lat: corner[1], Lng: corner[0]}) {
		t.Errorf("field 1 = %+v", first)
	}
	// Today plus the 7 forecast days, with the verdicts of the trafficability core.
	if len(first.Trafficability) != 8 || !first.Trafficability[0].Date.Equal(e.today()) || first.Trafficability[0].SoilState != domain.SoilWaterlogged {
		t.Fatalf("field 1 trafficability = %+v", first.Trafficability)
	}
	if got := methodOf(first.Trafficability[0], domain.MethodTractorBoom); got.Verdict != domain.VerdictUnfit {
		t.Errorf("tractor boom today = %+v", got)
	}
	if got := message.Fields[1].Trafficability; got == nil || len(got) != 0 {
		t.Errorf("field 2 without soil profile: trafficability = %+v, want empty (never invented)", got)
	}
	if events := e.logs.events(t, "planner.field_without_trafficability"); len(events) != 1 || events[0]["field_id"] != string(e.f2) || events[0]["reason"] != "soil_unknown" {
		t.Errorf("log events = %v", events)
	}
	if strings.Contains(e.logs.buf.String(), "fungicida") {
		t.Error("the text of the user must never be logged")
	}
}

func TestSendPlannerMessageKeepsTheConversation(t *testing.T) {
	e := newPlannerEnv(t)
	in := e.input(e.asAdminA())
	in.ConversationID = "c0ffee00-0000-4000-8000-000000000001"
	in.ProductKind = nil

	view, err := e.send().Execute(ctx(), in)
	assertNoError(t, err)
	if view.ConversationID != in.ConversationID || e.agent.ConversationIDs[0] != in.ConversationID {
		t.Errorf("conversation = %s (agent %s)", view.ConversationID, e.agent.ConversationIDs[0])
	}
	if e.agent.Messages[0].ProductKind != nil {
		t.Errorf("product kind = %v, want nil", *e.agent.Messages[0].ProductKind)
	}
}

func TestSendPlannerMessageAuthorization(t *testing.T) {
	tests := []struct {
		name   string
		modify func(e *plannerEnv, t *testing.T, in *usecase.SendPlannerMessageInput)
		want   error
	}{
		{"admin of the company", func(*plannerEnv, *testing.T, *usecase.SendPlannerMessageInput) {}, nil},
		{"operator inside the scope", func(e *plannerEnv, t *testing.T, in *usecase.SendPlannerMessageInput) {
			in.Actor = e.operatorOnly(t, "farm-a1")
		}, nil},
		{"without planner.use", func(_ *plannerEnv, _ *testing.T, in *usecase.SendPlannerMessageInput) {
			in.Actor = withoutPermission(in.Actor, domain.PermPlannerUse)
		}, usecase.ErrForbidden},
		{"farm of another company", func(e *plannerEnv, _ *testing.T, in *usecase.SendPlannerMessageInput) {
			in.Actor = e.asAdminB()
		}, usecase.ErrNotFound},
		{"unknown farm", func(_ *plannerEnv, _ *testing.T, in *usecase.SendPlannerMessageInput) {
			in.FarmID = "ghost"
		}, usecase.ErrNotFound},
		{"operator outside the scope", func(e *plannerEnv, t *testing.T, in *usecase.SendPlannerMessageInput) {
			in.Actor = e.operatorOnly(t, "farm-a2")
		}, usecase.ErrOutOfScope},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			e := newPlannerEnv(t)
			in := e.input(e.asAdminA())
			tt.modify(e, t, &in)
			_, err := e.send().Execute(ctx(), in)
			if tt.want == nil {
				assertNoError(t, err)
				return
			}
			assertIs(t, err, tt.want)
			if len(e.agent.Messages) != 0 {
				t.Error("the agent must not be called")
			}
		})
	}
}

func TestSendPlannerMessageValidation(t *testing.T) {
	tooMany := make([]domain.FieldID, 51)
	for i := range tooMany {
		tooMany[i] = domain.FieldID(fmt.Sprintf("f-%d", i))
	}
	tests := []struct {
		name   string
		modify func(e *plannerEnv, in *usecase.SendPlannerMessageInput)
		field  string
	}{
		{"blank text", func(_ *plannerEnv, in *usecase.SendPlannerMessageInput) { in.Text = "   " }, "text"},
		{"text too long", func(_ *plannerEnv, in *usecase.SendPlannerMessageInput) { in.Text = strings.Repeat("á", 2001) }, "text"},
		{"unknown product kind", func(_ *plannerEnv, in *usecase.SendPlannerMessageInput) {
			kind := "acaricide"
			in.ProductKind = &kind
		}, "context.product_kind"},
		{"no field", func(_ *plannerEnv, in *usecase.SendPlannerMessageInput) { in.FieldIDs = nil }, "context.field_ids"},
		{"more than 50 fields", func(_ *plannerEnv, in *usecase.SendPlannerMessageInput) { in.FieldIDs = tooMany }, "context.field_ids"},
		{"field of another farm", func(_ *plannerEnv, in *usecase.SendPlannerMessageInput) { in.FarmID = "farm-a2" }, "context.field_ids"},
		{"unknown field", func(e *plannerEnv, in *usecase.SendPlannerMessageInput) {
			in.FieldIDs = []domain.FieldID{e.f1, "ghost"}
		}, "context.field_ids"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			e := newPlannerEnv(t)
			in := e.input(e.asAdminA())
			tt.modify(e, &in)
			_, err := e.send().Execute(ctx(), in)
			assertValidationOn(t, err, tt.field)
			if len(e.agent.Messages) != 0 {
				t.Error("the agent must not be called")
			}
		})
	}
}

func TestSendPlannerMessageAcceptsTheLongestTextAndRepeatedFields(t *testing.T) {
	e := newPlannerEnv(t)
	in := e.input(e.asAdminA())
	in.Text = strings.Repeat("á", 2000)
	in.FieldIDs = []domain.FieldID{e.f1, e.f1}
	_, err := e.send().Execute(ctx(), in)
	assertNoError(t, err)
	if fields := e.agent.Messages[0].Fields; len(fields) != 1 {
		t.Errorf("fields = %d, want the repeated id once", len(fields))
	}
}

func TestSendPlannerMessageAgentFailures(t *testing.T) {
	tests := []struct {
		name string
		err  error
		want error
	}{
		{"agent unavailable", fmt.Errorf("planner agent: %w: timeout", usecase.ErrAgentUnavailable), usecase.ErrAgentUnavailable},
		{"weather unavailable", fmt.Errorf("planner agent: %w", usecase.ErrWeatherUnavailable), usecase.ErrWeatherUnavailable},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			e := newPlannerEnv(t)
			e.agent.Err = tt.err
			_, err := e.send().Execute(ctx(), e.input(e.asAdminA()))
			assertIs(t, err, tt.want)
		})
	}
}

func TestSendPlannerMessageSendsNoVerdictWhenTheCoreFails(t *testing.T) {
	e := newPlannerEnv(t)
	e.conditions.Fail("ReadFieldConditions", errBoom)

	_, err := e.send().Execute(ctx(), e.input(e.asAdminA()))
	assertNoError(t, err)
	for _, field := range e.agent.Messages[0].Fields {
		if field.Trafficability == nil || len(field.Trafficability) != 0 {
			t.Errorf("field %s: trafficability = %+v, want empty", field.Field.ID, field.Trafficability)
		}
	}
	events := e.logs.events(t, "planner.field_without_trafficability")
	if len(events) != 2 || events[0]["reason"] != "evaluation_failed" || events[0]["level"] != "WARN" {
		t.Errorf("log events = %v", events)
	}
}
