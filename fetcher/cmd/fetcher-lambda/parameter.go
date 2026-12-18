package main

import (
	"context"
	"errors"
	"fmt"
	"time"

	"github.com/aws/aws-sdk-go-v2/aws"
	"github.com/aws/aws-sdk-go-v2/config"
	"github.com/aws/aws-sdk-go-v2/service/ssm"
	"github.com/aws/smithy-go"
)

// Long enough for the library's own retries; a store that does not answer
// should fail the run, not use up its time.
const readTimeout = 20 * time.Second

// fromParameterStore reads one Systems Manager parameter, decrypted.
//
// Invariant: an error names the parameter and the kind of failure alone. The
// service's message can name the account and the role.
func fromParameterStore(ctx context.Context, name string) (string, error) {
	ctx, cancel := context.WithTimeout(ctx, readTimeout)
	defer cancel()
	settings, err := config.LoadDefaultConfig(ctx)
	if err != nil {
		return "", fmt.Errorf("could not read the parameter %q: the AWS settings are unusable", name)
	}
	answer, err := ssm.NewFromConfig(settings).GetParameter(ctx, &ssm.GetParameterInput{
		Name: aws.String(name), WithDecryption: aws.Bool(true),
	})
	if err != nil {
		kind := "no answer"
		var refused smithy.APIError
		if errors.As(err, &refused) {
			kind = refused.ErrorCode()
		}
		return "", fmt.Errorf("could not read the parameter %q: %s", name, kind)
	}
	return aws.ToString(answer.Parameter.Value), nil
}
