package usecase

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"slices"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/domain"
)

// Conversation of the Planner (ADR 0016 and 0026): the API checks the user,
// builds a snapshot of the fields of the screen (only what the user may see)
// and hands it to the spray-planner agent with the message. The agent keeps
// the conversation in memory, indexed by user and conversation.

// Limits of the request (PlannerMessageRequest). maxPlannerFields follows the
// limit of the agent route (MAX_FIELDS of the spray-planner).
const (
	maxPlannerTextLength = 2000
	maxPlannerFields     = 50
	// plannerTrafficabilityDays is the horizon sent to the agent: today plus the
	// longest projection of the trafficability core, so no planned day lacks a verdict.
	plannerTrafficabilityDays = maxTrafficabilityDays
)

var (
	// ErrOutOfScope means the farm belongs to the company but is outside the
	// farm_scope of the planning operator (403 out_of_scope).
	ErrOutOfScope = errors.New("farm out of scope")
	// ErrAgentUnavailable means the planner agent is down, timed out, refused the
	// call or answered something unusable (502 agent_unavailable). The planner
	// route also reports ErrWeatherUnavailable when the agent could not read the
	// forecast (502 weather_unavailable). Nothing is invented in either case.
	ErrAgentUnavailable = errors.New("planner agent unavailable")
)

// productKinds are the kinds of product of the contract (ProductKind).
var productKinds = []string{"fungicide", "insecticide", "herbicide", "foliar", "other"}

// ---- agent port ----------------------------------------------------------------------

// PlannerFieldSnapshot is what the agent learns about one field of the request.
type PlannerFieldSnapshot struct {
	Field    domain.Field
	FarmName string
	AreaHa   float64
	// Location is a point surely inside the field (it locates the forecast).
	Location domain.GeoPoint
	// Trafficability holds the verdict per day (today first). It is empty when
	// the soil state of today is unknown: the agent then gets no verdict
	// rather than an invented one.
	Trafficability []domain.TrafficabilityDay
}

// PlannerAgentMessage is one message of a user to the agent, with the snapshot.
type PlannerAgentMessage struct {
	// UserID is opaque to the agent; it prefixes the memory of the conversation.
	UserID      domain.UserID
	Text        string
	ProductKind *string
	Fields      []PlannerFieldSnapshot
}

// ConsultedSource is a source the agent really consulted ("O agente consultou").
type ConsultedSource struct {
	Kind   string
	Title  string
	Detail string
}

// PlannerAgentReply is the answer of the agent.
type PlannerAgentReply struct {
	Text      string
	Consulted []ConsultedSource
}

// PlannerAgent talks to the spray-planner agent. Failures wrap
// ErrAgentUnavailable, or ErrWeatherUnavailable when the agent says the
// forecast is down.
type PlannerAgent interface {
	SendMessage(ctx context.Context, conversationID string, message PlannerAgentMessage) (PlannerAgentReply, error)
}

// ---- use case ------------------------------------------------------------------------

// SendPlannerMessageDeps are the dependencies of SendPlannerMessage.
type SendPlannerMessageDeps struct {
	Farms    FarmReader
	Fields   FieldReader
	Measurer PerimeterMeasurer
	// Trafficability is the same core as GET .../trafficability (ADR 0022).
	Trafficability *TrafficabilityEvaluator
	Agent          PlannerAgent
	Clock          Clock
	IDs            IDGenerator
	// Log receives the fields sent without a verdict; never the text of the user.
	Log *slog.Logger
}

// SendPlannerMessageInput is the request of POST /planner/messages. The
// adapter has already checked the shape of the ids.
type SendPlannerMessageInput struct {
	Actor domain.Principal
	// ConversationID is empty on the first message.
	ConversationID string
	Text           string
	FarmID         domain.FarmID
	FieldIDs       []domain.FieldID
	ProductKind    *string
}

// PlannerReplyView is the answer of the route, without the parts the agent
// does not produce yet (plan and suggestions).
type PlannerReplyView struct {
	ConversationID string
	MessageID      string
	Text           string
	CreatedAt      time.Time
	Consulted      []ConsultedSource
}

// SendPlannerMessage sends a message of the user to the planner agent.
type SendPlannerMessage struct {
	deps SendPlannerMessageDeps
}

// NewSendPlannerMessage builds the use case.
func NewSendPlannerMessage(deps SendPlannerMessageDeps) *SendPlannerMessage {
	if deps.Log == nil {
		deps.Log = slog.New(slog.DiscardHandler)
	}
	return &SendPlannerMessage{deps: deps}
}

// Execute requires planner.use; a farm of another company is ErrNotFound and
// one outside the scope of the caller ErrOutOfScope; every field must be of
// the farm. Nothing is written: the reply is only a proposal.
func (uc *SendPlannerMessage) Execute(ctx context.Context, in SendPlannerMessageInput) (PlannerReplyView, error) {
	if err := requireCan(in.Actor, domain.PermPlannerUse); err != nil {
		return PlannerReplyView{}, err
	}
	fieldIDs, err := checkPlannerMessage(in)
	if err != nil {
		return PlannerReplyView{}, err
	}
	farm, err := uc.deps.Farms.FindFarm(ctx, in.Actor.CompanyID, in.FarmID)
	if err != nil {
		return PlannerReplyView{}, fmt.Errorf("find farm: %w", err)
	}
	if !in.Actor.FarmScope.Allows(in.FarmID) {
		return PlannerReplyView{}, fmt.Errorf("planner farm %s: %w", in.FarmID, ErrOutOfScope)
	}
	listings, err := uc.selectFields(ctx, in.Actor.CompanyID, in.FarmID, fieldIDs)
	if err != nil {
		return PlannerReplyView{}, err
	}
	snapshots := make([]PlannerFieldSnapshot, 0, len(listings))
	for _, listing := range listings {
		snapshot, err := uc.snapshot(ctx, farm.Farm, listing)
		if err != nil {
			return PlannerReplyView{}, err
		}
		snapshots = append(snapshots, snapshot)
	}

	conversationID := in.ConversationID
	if conversationID == "" {
		conversationID = uc.deps.IDs.NewID()
	}
	reply, err := uc.deps.Agent.SendMessage(ctx, conversationID, PlannerAgentMessage{
		UserID: in.Actor.UserID, Text: in.Text, ProductKind: in.ProductKind, Fields: snapshots,
	})
	if err != nil {
		return PlannerReplyView{}, fmt.Errorf("send planner message: %w", err)
	}
	return PlannerReplyView{
		ConversationID: conversationID, MessageID: uc.deps.IDs.NewID(), Text: reply.Text,
		CreatedAt: uc.deps.Clock.Now(), Consulted: reply.Consulted,
	}, nil
}

// checkPlannerMessage validates the text, the product kind and the field ids,
// and returns the ids without repetitions, in the order received.
func checkPlannerMessage(in SendPlannerMessageInput) ([]domain.FieldID, error) {
	var problems domain.Violations
	switch length := utf8.RuneCountInString(in.Text); {
	case strings.TrimSpace(in.Text) == "":
		problems.Add("text", "informe a mensagem")
	case length > maxPlannerTextLength:
		problems.Add("text", fmt.Sprintf("a mensagem deve ter no máximo %d caracteres", maxPlannerTextLength))
	}
	if in.ProductKind != nil && !slices.Contains(productKinds, *in.ProductKind) {
		problems.Add("context.product_kind", "tipo de produto desconhecido")
	}
	fieldIDs := make([]domain.FieldID, 0, len(in.FieldIDs))
	seen := make(map[domain.FieldID]bool, len(in.FieldIDs))
	for _, id := range in.FieldIDs {
		if !seen[id] {
			seen[id] = true
			fieldIDs = append(fieldIDs, id)
		}
	}
	switch {
	case len(fieldIDs) == 0:
		problems.Add("context.field_ids", "selecione ao menos um talhão")
	case len(fieldIDs) > maxPlannerFields:
		problems.Add("context.field_ids", fmt.Sprintf("selecione no máximo %d talhões", maxPlannerFields))
	}
	return fieldIDs, problems.Err()
}

// selectFields returns the requested fields of the farm, in the order asked.
// A field that is not in the farm (or in the company) is a validation error:
// the farm was found, so the request itself is inconsistent.
func (uc *SendPlannerMessage) selectFields(ctx context.Context, companyID domain.CompanyID, farmID domain.FarmID, ids []domain.FieldID) ([]FieldListing, error) {
	listings, err := uc.deps.Fields.ListFields(ctx, companyID, farmID)
	if err != nil {
		return nil, fmt.Errorf("list fields: %w", err)
	}
	byID := make(map[domain.FieldID]FieldListing, len(listings))
	for _, listing := range listings {
		byID[listing.Field.ID] = listing
	}
	selected := make([]FieldListing, 0, len(ids))
	for _, id := range ids {
		listing, ok := byID[id]
		if !ok {
			return nil, domain.Invalid("context.field_ids", "talhão %s não pertence à fazenda", id)
		}
		selected = append(selected, listing)
	}
	return selected, nil
}

// snapshot reads the point inside the field and its trafficability. The
// polygon of a field is required (NOT NULL), so every field has a point.
func (uc *SendPlannerMessage) snapshot(ctx context.Context, farm domain.Farm, listing FieldListing) (PlannerFieldSnapshot, error) {
	field := listing.Field
	measure, err := uc.deps.Measurer.MeasurePerimeter(ctx, domain.Perimeter{field.Polygon})
	if err != nil {
		return PlannerFieldSnapshot{}, fmt.Errorf("measure field %s: %w", field.ID, err)
	}
	return PlannerFieldSnapshot{
		Field: field, FarmName: farm.Name, AreaHa: listing.AreaHa, Location: measure.InteriorPoint,
		Trafficability: uc.trafficability(ctx, field),
	}, nil
}

// trafficability returns the verdict per day, or none when the core cannot
// tell the soil of today (no texture, no rain source, forecast down without a
// gauge) or fails. A field without a verdict never stops the conversation:
// the agent treats a day without a verdict as attention (ADR 0025).
func (uc *SendPlannerMessage) trafficability(ctx context.Context, field domain.Field) []domain.TrafficabilityDay {
	logger := uc.deps.Log.With("company_id", field.CompanyID, "farm_id", field.FarmID, "field_id", field.ID)
	view, err := uc.deps.Trafficability.Evaluate(ctx, FieldRef{CompanyID: field.CompanyID, FarmID: field.FarmID, FieldID: field.ID}, plannerTrafficabilityDays)
	if err != nil {
		logger.WarnContext(ctx, "planner.field_without_trafficability", "reason", "evaluation_failed", "error", err)
		return []domain.TrafficabilityDay{}
	}
	if !view.Soil.State.Known() {
		logger.InfoContext(ctx, "planner.field_without_trafficability", "reason", "soil_unknown", "data_issues", view.DataIssues)
		return []domain.TrafficabilityDay{}
	}
	return view.Plan.Days
}
