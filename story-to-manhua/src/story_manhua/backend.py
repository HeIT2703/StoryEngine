"""Pin the user-selected MOSS backend and its actual reference behavior."""

MODEL_ALIAS = "moss"
MODEL_ID = "moss_anime_turbo_aio"
MODEL_LABEL = "MOSS Anime Turbo AIO (INT8 ConvRot, 4 steps)"
MODEL_SPEC = {"model": MODEL_ALIAS, "model_id": MODEL_ID, "reference_conditioning": True,
              "reference_mode": "semantic_whole_image", "consistency_policy": "moss_semantic_reference_v1"}
