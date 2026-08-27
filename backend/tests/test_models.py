from app.models.ngo import NgoMatchingProfile, NgoIdentity, NgoCluster
from app.models.opportunity import Opportunity, SeenUrl, SourceSyncState, ClusterQueryState
from app.models.match import Match

def test_models_have_expected_tablenames():
    assert NgoMatchingProfile.__tablename__ == "ngo_matching_profile"
    assert NgoIdentity.__tablename__ == "ngo_identity"
    assert NgoCluster.__tablename__ == "ngo_clusters"
    assert Opportunity.__tablename__ == "opportunities"
    assert SeenUrl.__tablename__ == "seen_urls"
    assert SourceSyncState.__tablename__ == "source_sync_state"
    assert ClusterQueryState.__tablename__ == "cluster_query_state"
    assert Match.__tablename__ == "matches"

def test_ngo_identity_has_no_plaintext_name_field():
    columns = {c.name for c in NgoIdentity.__table__.columns}
    assert "legal_name" not in columns
    assert "legal_name_enc" in columns

def test_ngo_matching_profile_has_auth_user_id():
    cols = {c.name for c in NgoMatchingProfile.__table__.columns}
    assert "auth_user_id" in cols

def test_ngo_google_connection_model_shape():
    from app.models.google_connection import NgoGoogleConnection
    cols = {c.name for c in NgoGoogleConnection.__table__.columns}
    assert cols == {
        "ngo_id", "access_token_enc", "refresh_token_enc", "scopes",
        "connected_at", "revoked_at",
    }
