package main

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
)

// fakeParameterStore answers as Systems Manager does, for the AWS library to
// ask, and leaves the machine's own AWS settings unread.
func fakeParameterStore(t *testing.T, status int, answer string) *[]map[string]any {
	t.Helper()
	var asked []map[string]any
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("X-Amz-Target") != "AmazonSSM.GetParameter" {
			t.Errorf("asked for %q", r.Header.Get("X-Amz-Target"))
		}
		var body map[string]any
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
			t.Error(err)
		}
		asked = append(asked, body)
		w.Header().Set("Content-Type", "application/x-amz-json-1.1")
		w.WriteHeader(status)
		_, _ = w.Write([]byte(answer))
	}))
	t.Cleanup(server.Close)
	nowhere := filepath.Join(t.TempDir(), "none")
	for name, value := range map[string]string{
		"AWS_ENDPOINT_URL": server.URL, "AWS_REGION": "us-east-1",
		"AWS_ACCESS_KEY_ID": "local", "AWS_SECRET_ACCESS_KEY": "local-secret", "AWS_SESSION_TOKEN": "",
		"AWS_CONFIG_FILE": nowhere, "AWS_SHARED_CREDENTIALS_FILE": nowhere, "AWS_PROFILE": "",
	} {
		t.Setenv(name, value)
	}
	return &asked
}

func TestReadsAParameterDecrypted(t *testing.T) {
	asked := fakeParameterStore(t, http.StatusOK, `{"Parameter": {"Name": "/example/one", "Value": "opened"}}`)
	value, err := fromParameterStore(context.Background(), "/example/one")
	if err != nil || value != "opened" {
		t.Fatalf("read %q, %v", value, err)
	}
	if len(*asked) != 1 || (*asked)[0]["Name"] != "/example/one" || (*asked)[0]["WithDecryption"] != true {
		t.Errorf("asked %v, want the one parameter by name, decrypted", *asked)
	}
}

func TestARefusedReadNamesTheParameterAndTheKindAlone(t *testing.T) {
	fakeParameterStore(t, http.StatusBadRequest,
		`{"__type": "AccessDeniedException", "message": "User arn:aws:sts::000000000000:assumed-role/example may not"}`)
	_, err := fromParameterStore(context.Background(), "/example/one")
	if err == nil {
		t.Fatal("a refused read gave no error")
	}
	message := err.Error()
	if !strings.Contains(message, "/example/one") || !strings.Contains(message, "AccessDeniedException") {
		t.Errorf("%q does not name the parameter and the kind", message)
	}
	if strings.Contains(message, "arn:") {
		t.Errorf("%q repeats the server's message", message)
	}
}
