// Package agentclient calls the spray-planner agent over the internal network
// (ADR 0026): POST /v1/conversations/{conversation_id}/messages with the
// message of the user and the snapshot of the fields, authenticated by a
// secret shared with the agent. The client only translates; it decides nothing.
package agentclient

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"

	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/domain"
	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/usecase"
)

// Defaults of Config.
const (
	DefaultTimeout  = 60 * time.Second
	DefaultMaxBytes = int64(1 << 20)

	dateLayout = "2006-01-02"
	// Codes of the 502 answer of the agent route.
	codeWeatherUnavailable = "weather_unavailable"
)

// consultedKinds are the kinds of the contract (ConsultedSource.kind).
var consultedKinds = map[string]bool{"weather": true, "conditions": true, "product_rules": true, "operational_capacity": true}

// Config holds the client settings; zero Timeout and MaxBytes take the defaults.
type Config struct {
	BaseURL string
	// Token is the secret shared with the agent; it is never logged nor put in an error.
	Token    string
	Timeout  time.Duration
	MaxBytes int64
}

// Client implements usecase.PlannerAgent.
type Client struct {
	http *http.Client
	cfg  Config
}

// NewClient builds the client. A nil httpClient gets one that follows no
// redirect: the agent lives in the internal network and never redirects.
func NewClient(cfg Config, httpClient *http.Client) (*Client, error) {
	cfg.BaseURL = strings.TrimRight(strings.TrimSpace(cfg.BaseURL), "/")
	if cfg.BaseURL == "" {
		return nil, errors.New("agentclient: a base url is required")
	}
	if cfg.Token == "" {
		return nil, errors.New("agentclient: a token is required")
	}
	if cfg.Timeout <= 0 {
		cfg.Timeout = DefaultTimeout
	}
	if cfg.MaxBytes <= 0 {
		cfg.MaxBytes = DefaultMaxBytes
	}
	if httpClient == nil {
		httpClient = &http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	}
	return &Client{http: httpClient, cfg: cfg}, nil
}

// SendMessage implements usecase.PlannerAgent. A 502 weather_unavailable of
// the agent wraps usecase.ErrWeatherUnavailable; every other failure (network,
// timeout, status, size, malformed answer) wraps usecase.ErrAgentUnavailable.
func (c *Client) SendMessage(ctx context.Context, conversationID string, message usecase.PlannerAgentMessage) (usecase.PlannerAgentReply, error) {
	payload, err := json.Marshal(requestBodyOf(message))
	if err != nil {
		return usecase.PlannerAgentReply{}, unavailable(fmt.Errorf("encode request: %w", err))
	}
	ctx, cancel := context.WithTimeout(ctx, c.cfg.Timeout)
	defer cancel()
	endpoint := c.cfg.BaseURL + "/v1/conversations/" + url.PathEscape(conversationID) + "/messages"
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, endpoint, bytes.NewReader(payload))
	if err != nil {
		return usecase.PlannerAgentReply{}, unavailable(errors.New("build request"))
	}
	request.Header.Set("Authorization", "Bearer "+c.cfg.Token)
	request.Header.Set("Content-Type", "application/json")
	request.Header.Set("Accept", "application/json")

	response, err := c.http.Do(request)
	if err != nil {
		return usecase.PlannerAgentReply{}, unavailable(fmt.Errorf("request failed: %w", unwrapURLError(err)))
	}
	defer func() { _ = response.Body.Close() }()
	body, err := io.ReadAll(io.LimitReader(response.Body, c.cfg.MaxBytes+1))
	if err != nil {
		return usecase.PlannerAgentReply{}, unavailable(fmt.Errorf("read body: %w", unwrapURLError(err)))
	}
	if int64(len(body)) > c.cfg.MaxBytes {
		return usecase.PlannerAgentReply{}, unavailable(fmt.Errorf("answer larger than %d bytes", c.cfg.MaxBytes))
	}
	switch response.StatusCode {
	case http.StatusOK:
		return parseReply(body)
	case http.StatusBadGateway:
		return usecase.PlannerAgentReply{}, agentFailure(body)
	default:
		return usecase.PlannerAgentReply{}, unavailable(fmt.Errorf("unexpected status %d", response.StatusCode))
	}
}

func unavailable(cause error) error {
	return fmt.Errorf("planner agent: %w: %w", usecase.ErrAgentUnavailable, cause)
}

// agentFailure translates the honest error of the agent route.
func agentFailure(body []byte) error {
	var answer struct {
		Code string `json:"code"`
	}
	if err := json.Unmarshal(body, &answer); err != nil {
		return unavailable(errors.New("status 502 with a malformed body"))
	}
	if answer.Code == codeWeatherUnavailable {
		return fmt.Errorf("planner agent: %w", usecase.ErrWeatherUnavailable)
	}
	return unavailable(fmt.Errorf("status 502 %q", answer.Code))
}

// replyBody is the 200 answer of the agent route.
type replyBody struct {
	Message *struct {
		Text string `json:"text"`
	} `json:"message"`
	Consulted []struct {
		Kind   string `json:"kind"`
		Title  string `json:"title"`
		Detail string `json:"detail"`
	} `json:"consulted"`
}

// parseReply requires a non blank text. A source of an unknown kind is left
// out: the front only knows the kinds of the contract.
func parseReply(body []byte) (usecase.PlannerAgentReply, error) {
	var answer replyBody
	if err := json.Unmarshal(body, &answer); err != nil {
		return usecase.PlannerAgentReply{}, unavailable(errors.New("malformed answer"))
	}
	if answer.Message == nil || strings.TrimSpace(answer.Message.Text) == "" {
		return usecase.PlannerAgentReply{}, unavailable(errors.New("answer without text"))
	}
	reply := usecase.PlannerAgentReply{Text: answer.Message.Text, Consulted: make([]usecase.ConsultedSource, 0, len(answer.Consulted))}
	for _, source := range answer.Consulted {
		if consultedKinds[source.Kind] {
			reply.Consulted = append(reply.Consulted, usecase.ConsultedSource{Kind: source.Kind, Title: source.Title, Detail: source.Detail})
		}
	}
	return reply, nil
}

// ---- request body ----------------------------------------------------------------------

type requestBody struct {
	UserID      string      `json:"user_id"`
	Text        string      `json:"text"`
	ProductKind *string     `json:"product_kind"`
	Fields      []fieldBody `json:"fields"`
}

type cropBody struct {
	Code string `json:"code"`
	Name string `json:"name"`
}

// fieldBody follows the field snapshot of the agent route, in the format of
// the openapi.yaml.
type fieldBody struct {
	ID       string   `json:"id"`
	FarmID   string   `json:"farm_id"`
	FarmName string   `json:"farm_name"`
	Name     string   `json:"name"`
	Block    *string  `json:"block"`
	Variety  *string  `json:"variety"`
	Crop     cropBody `json:"crop"`
	// AreaHa is decimal text, as the agent keeps areas in Decimal.
	AreaHa    string  `json:"area_ha"`
	Latitude  float64 `json:"latitude"`
	Longitude float64 `json:"longitude"`
	// LastApplication is always null: applications are not stored yet
	// (GET /applications is still planned). The agent then sees no history.
	LastApplication *struct{}           `json:"last_application"`
	Trafficability  []trafficabilityDay `json:"trafficability"`
}

type trafficabilityDay struct {
	Date      string              `json:"date"`
	SoilState string              `json:"soil_state"`
	Methods   []methodEligibility `json:"methods"`
}

type methodEligibility struct {
	Method            string   `json:"method"`
	Verdict           string   `json:"verdict"`
	Reasons           []string `json:"reasons"`
	AreaAboveLimitPct *float64 `json:"area_above_limit_pct"`
}

func requestBodyOf(message usecase.PlannerAgentMessage) requestBody {
	body := requestBody{
		UserID: string(message.UserID), Text: message.Text, ProductKind: message.ProductKind,
		Fields: make([]fieldBody, 0, len(message.Fields)),
	}
	for _, snapshot := range message.Fields {
		body.Fields = append(body.Fields, fieldBodyOf(snapshot))
	}
	return body
}

func fieldBodyOf(snapshot usecase.PlannerFieldSnapshot) fieldBody {
	field := snapshot.Field
	return fieldBody{
		ID: string(field.ID), FarmID: string(field.FarmID), FarmName: snapshot.FarmName, Name: field.Name,
		Block: field.Block, Variety: field.Variety, Crop: cropBody{Code: field.Crop.Code, Name: field.Crop.Name},
		AreaHa:   strconv.FormatFloat(snapshot.AreaHa, 'f', -1, 64),
		Latitude: snapshot.Location.Lat, Longitude: snapshot.Location.Lng,
		Trafficability: trafficabilityOf(snapshot.Trafficability),
	}
}

// trafficabilityOf uses the codes of GET .../trafficability (TrafficabilityDay).
func trafficabilityOf(days []domain.TrafficabilityDay) []trafficabilityDay {
	out := make([]trafficabilityDay, 0, len(days))
	for _, day := range days {
		item := trafficabilityDay{Date: day.Date.Format(dateLayout), SoilState: string(day.SoilState), Methods: make([]methodEligibility, 0, len(day.Methods))}
		for _, method := range day.Methods {
			reasons := make([]string, 0, len(method.Reasons))
			for _, reason := range method.Reasons {
				reasons = append(reasons, string(reason))
			}
			item.Methods = append(item.Methods, methodEligibility{
				Method: string(method.Method), Verdict: string(method.Verdict), Reasons: reasons, AreaAboveLimitPct: method.AreaAboveLimitPct,
			})
		}
		out = append(out, item)
	}
	return out
}

// unwrapURLError drops the *url.Error wrapper, which embeds the request URL.
func unwrapURLError(err error) error {
	var urlErr *url.Error
	if errors.As(err, &urlErr) {
		return urlErr.Err
	}
	return err
}

var _ usecase.PlannerAgent = (*Client)(nil)

// Disabled is the agent when API_PLANNER_AGENT_TOKEN is not set: every
// message fails with usecase.ErrAgentUnavailable (502 agent_unavailable), and
// the rest of the API works.
type Disabled struct{}

// SendMessage implements usecase.PlannerAgent.
func (Disabled) SendMessage(context.Context, string, usecase.PlannerAgentMessage) (usecase.PlannerAgentReply, error) {
	return usecase.PlannerAgentReply{}, unavailable(errors.New("API_PLANNER_AGENT_TOKEN is not set"))
}

var _ usecase.PlannerAgent = Disabled{}
