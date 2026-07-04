    # Check for purchase events
    for tid, track in tracks.items():
        if track.inside_cashier and track.cashier_time >= cashier_min_frames:
            if not track.purchased:
                track.purchased = True
                total_buyers += 1
                event = PurchaseEvent(
                    event_type=EventType.PURCHASE,
                    source="indoor_camera",
                    payload={
                        "track_id": tid,
                        "time_sec": time_sec,
                        "dwell_time_sec": format_time(track.cashier_time / fps),
                    },
                    metadata={"frame_idx": frame_idx},
                )
                if event_bus:
                    event_bus.publish(event)
                finished.append(event.to_dict())
