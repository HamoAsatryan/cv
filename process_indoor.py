    if point_in_polygon(foot, ic.cashier_zone):
        track.cashier_frames += 1
        track.max_cashier_frames = max(
            track.max_cashier_frames, track.cashier_frames
        )
        if track.cashier_frames >= cashier_min_frames and not track.visited_cashier:
            track.visited_cashier = True
            total_buyers += 1
            event = PurchaseEvent(
                event_type=EventType.PURCHASE,
                source="indoor_camera",
                payload={
                    "track_id": tid,
                    "time_sec": time_sec,
                    "cashier_seconds": seconds_in_zone,
                },
                metadata={"frame_idx": frame_idx},
            )
            if event_bus:
                event_bus.publish(event)
            finished.append(event.to_dict())
    else:
        # Left the zone -> the consecutive run ends.
        track.cashier_frames = 0
