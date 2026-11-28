"""Previsão de chegada de ônibus (Nível 1 do desafio) sobre o GPS e o GTFS da SMTR.

Só stdlib; ainda não ligado à API. Quem expuser isto marca `origem`: "historico" quando a
previsão vem só dos sábados passados, "ao_vivo" quando usa o GPS do dia.
"""

from app.mobilidade.predictor import ArrivalModel, VehicleState, predict_arrival, vehicle_state

__all__ = ["ArrivalModel", "VehicleState", "predict_arrival", "vehicle_state"]
