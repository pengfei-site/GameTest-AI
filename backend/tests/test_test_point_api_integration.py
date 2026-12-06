                        raise HTTPException(
                            status_code=500,
                            detail={
                                "code": "G7_INJECTED_HTTP_FAILURE",
                                "message": "Injected failure after G7 write-set flush",
                            },
                        )

                    with patch.object(
                        _TestCaseGenerationService,
                        "create_batch",
                        new=fail_after_g7_flush,
                    ):
                        rollback_http_response = await client.post(
                            g7_api_url,
                            headers={
                                **headers,
                                "Idempotency-Key": rollback_http_key,
                            },
                            json={"generation_profile": g7_generation_profile},
                        )
                    assert rollback_http_response.status_code == 500
                    rollback_http_batch_id = rollback_http_ids["batch_id"]
                    rollback_http_task_id = rollback_http_ids["task_id"]

                    # A fresh PostgreSQL Session must see none of the staged rows.
                    async with factory() as rollback_http_verify:
                        assert (
                            await rollback_http_verify.scalar(
                                select(func.count())
                                .select_from(_TestCaseGenerationBatch)