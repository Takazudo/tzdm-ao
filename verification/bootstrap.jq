# Run only for a script-API deployment. Never infer expected IDs from live state.
def uuid: type == "string" and test("^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$");

($deployment | uuid) and ($version | uuid) and
(.deployments | .success == true and
  (.result.deployments | type == "array" and length == 1 and
    (.[0] | .source == "api" and .id == $deployment and
      (.versions | type == "array" and length == 1 and
        .[0].version_id == $version and .[0].percentage == 100)))) and
(.domains | .success == true and
  (.result_info.total_count == null or .result_info.total_count == 1) and
  (.result_info.total_pages == null or .result_info.total_pages == 1) and
  (.result | type == "array" and length == 1 and
    (.[0] | .service == "tzdm-ao" and .hostname == "tzdm-ao.zudolab.dev" and
      .environment == "production" and .enabled != false)))
