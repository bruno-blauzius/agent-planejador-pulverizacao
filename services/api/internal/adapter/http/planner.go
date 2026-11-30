package httpadapter

import (
	"context"
	"log/slog"
	"net/http"
	"strconv"
	"time"

	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/domain"
	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/usecase"
)

// maxPlannerBodyBytes bounds the body of POST /planner/messages: 2000
// characters of text (up to 8 KiB in UTF-8) and up to 50 field ids.
const maxPlannerBodyBytes = 32 << 10

// PlannerMessageSender sends a message to the planner agent.
type PlannerMessageSender interface {
	Execute(ctx context.Context, in usecase.SendPlannerMessageInput) (usecase.PlannerReplyView, error)
}

// PlannerHandler serves the implemented operations of the Planner tag (ADR 0026).
type PlannerHandler struct {
	logger *slog.Logger
	send   PlannerMessageSender
}

// NewPlannerHandler builds the handler.
func NewPlannerHandler(logger *slog.Logger, send PlannerMessageSender) *PlannerHandler {
	return &PlannerHandler{logger: logger, send: send}
}

// Register attaches the routes (protected; planner.use is checked by the use case).
func (h *PlannerHandler) Register(routes Routes) {
	routes.Protected(http.MethodPost, "/planner/messages", serve(h.logger, h.sendMessage))
}

// plannerMessageBody is PlannerMessageRequest.
type plannerMessageBody struct {
	ConversationID *string             `json:"conversation_id"`
	Text           string              `json:"text"`
	Context        *plannerContextBody `json:"context"`
}

// plannerContextBody is PlannerContext.
type plannerContextBody struct {
	FarmID      string   `json:"farm_id"`
	FieldIDs    []string `json:"field_ids"`
	ProductKind *string  `json:"product_kind"`
}

// input checks the shape of the ids (UUIDs); the use case checks the rest.
func (b plannerMessageBody) input(actor domain.Principal) (usecase.SendPlannerMessageInput, error) {
	in := usecase.SendPlannerMessageInput{Actor: actor, Text: b.Text}
	var problems domain.Violations
	if b.ConversationID != nil {
		id, ok := canonicalUUID(*b.ConversationID)
		if !ok {
			problems.Add("conversation_id", "identificador inválido")
		}
		in.ConversationID = id
	}
	if b.Context == nil {
		problems.Add("context", "informe o contexto da tela")
		return in, problems.Err()
	}
	farmID, ok := canonicalUUID(b.Context.FarmID)
	if !ok {
		problems.Add("context.farm_id", "identificador inválido")
	}
	in.FarmID = domain.FarmID(farmID)
	for i, raw := range b.Context.FieldIDs {
		id, ok := canonicalUUID(raw)
		if !ok {
			problems.Add("context.field_ids."+strconv.Itoa(i), "identificador inválido")
			continue
		}
		in.FieldIDs = append(in.FieldIDs, domain.FieldID(id))
	}
	in.ProductKind = b.Context.ProductKind
	return in, problems.Err()
}

// plannerReplyBody is PlannerReply. The agent does not propose a structured
// plan nor suggestions yet (ADR 0026, pending 1): plan is null and
// suggestions is empty.
type plannerReplyBody struct {
	ConversationID string                `json:"conversation_id"`
	Message        plannerMessageOutBody `json:"message"`
	Consulted      []consultedSourceBody `json:"consulted"`
	Plan           any                   `json:"plan"`
	Suggestions    []string              `json:"suggestions"`
}

type plannerMessageOutBody struct {
	ID        string    `json:"id"`
	Text      string    `json:"text"`
	CreatedAt time.Time `json:"created_at"`
}

type consultedSourceBody struct {
	Kind   string `json:"kind"`
	Title  string `json:"title"`
	Detail string `json:"detail"`
}

func plannerReplyBodyOf(view usecase.PlannerReplyView) plannerReplyBody {
	consulted := make([]consultedSourceBody, 0, len(view.Consulted))
	for _, source := range view.Consulted {
		consulted = append(consulted, consultedSourceBody{Kind: source.Kind, Title: source.Title, Detail: source.Detail})
	}
	return plannerReplyBody{
		ConversationID: view.ConversationID,
		Message:        plannerMessageOutBody{ID: view.MessageID, Text: view.Text, CreatedAt: view.CreatedAt.UTC()},
		Consulted:      consulted,
		Suggestions:    []string{},
	}
}

func (h *PlannerHandler) sendMessage(w http.ResponseWriter, r *http.Request, actor domain.Principal) (response, error) {
	var body plannerMessageBody
	if err := decodeJSONWithin(w, r, &body, maxPlannerBodyBytes); err != nil {
		return response{}, err
	}
	in, err := body.input(actor)
	if err != nil {
		return response{}, err
	}
	view, err := h.send.Execute(r.Context(), in)
	if err != nil {
		return response{}, err
	}
	return okResponse(plannerReplyBodyOf(view)), nil
}
