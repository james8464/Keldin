# Local model client selection

An execution trace found two untested client factories. Existing AQA Computer Science and Edexcel Economics adapter tests supplied their own clients, so they never exercised the fallback construction path.

The new cases construct each real client with a named model and a non-default loopback port. They verify the local provider, model, normalised endpoint and absence of a hosted key. No model is loaded and no paper content is sent. These checks complement the existing generic type fixtures, frozen context, adapter identity and invalid blueprint tests. They cannot establish model quality.
