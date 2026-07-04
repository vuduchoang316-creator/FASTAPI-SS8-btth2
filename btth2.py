import re
from datetime import date
from enum import Enum
from typing import List, Optional
from fastapi import FastAPI, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator

app = FastAPI(title="IT Asset Management API")


class AssetStatus(str, Enum):
    READY = "READY"
    ALLOCATED = "ALLOCATED"
    REPAIRING = "REPAIRING"
    SCRAPPED = "SCRAPPED"


class AssetBase(BaseModel):
    serial_number: str = Field(..., description="Mã số tài sản duy nhất")
    model: str = Field(..., min_length=2, max_length=255)
    stock_available: int = Field(..., ge=0)
    status: AssetStatus


class AssetCreate(AssetBase):
    pass


class AssetUpdate(AssetBase):
    pass


class AssetResponse(AssetBase):
    id: int


class AllocationCreate(BaseModel):
    asset_id: int
    employee_email: str
    allocated_quantity: int = Field(..., gt=0)
    start_date: date
    duration_months: int = Field(..., ge=1, le=12)

    @field_validator("employee_email")
    @classmethod
    def validate_email_regex(cls, v: str) -> str:
        email_regex = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
        if not re.match(email_regex, v):
            raise ValueError("Định dạng email của nhân viên không hợp lệ")
        return v


class AllocationResponse(AllocationCreate):
    id: int


assets_db = [
    {"id": 1, "serial_number": "SN-MAC-01", "model": "MacBook Pro M3", "stock_available": 5, "status": "READY"},
    {"id": 2, "serial_number": "SN-DELL-02", "model": "Dell UltraSharp 27", "stock_available": 10, "status": "READY"},
    {"id": 3, "serial_number": "SN-THINK-03", "model": "ThinkPad X1 Carbon", "stock_available": 0, "status": "REPAIRING"}
]

allocations_db = [
    {
        "id": 1,
        "asset_id": 1,
        "employee_email": "dev.nguyen@company.com",
        "allocated_quantity": 1,
        "start_date": "2026-07-01",
        "duration_months": 12
    }
]

asset_id_counter = 4
allocation_id_counter = 2


@app.post("/assets", response_model=AssetResponse, status_code=status.HTTP_201_CREATED)
def create_asset(asset_data: AssetCreate):
    global asset_id_counter
    for asset in assets_db:
        if asset["serial_number"] == asset_data.serial_number:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Serial number '{asset_data.serial_number}' already exists."
            )
    
    new_asset = asset_data.model_dump()
    new_asset["id"] = asset_id_counter
    assets_db.append(new_asset)
    asset_id_counter += 1
    return new_asset


@app.get("/assets", response_model=List[AssetResponse])
def get_assets(
    keyword: Optional[str] = Query(None),
    status: Optional[AssetStatus] = Query(None),
    min_stock: Optional[int] = Query(None, ge=0)
):
    filtered_assets = assets_db
    
    if keyword:
        try:
            pattern = re.compile(keyword, re.IGNORECASE)
            filtered_assets = [
                a for a in filtered_assets 
                if pattern.search(a["serial_number"]) or pattern.search(a["model"])
            ]
        except re.error:
            raise HTTPException(status_code=400, detail="Invalid regex pattern in keyword.")

    if status:
        filtered_assets = [a for a in filtered_assets if a["status"] == status]

    if min_stock is not None:
        filtered_assets = [a for a in filtered_assets if a["stock_available"] >= min_stock]

    return filtered_assets


@app.get("/assets/{asset_id}", response_model=AssetResponse)
def get_asset_by_id(asset_id: int):
    for asset in assets_db:
        if asset["id"] == asset_id:
            return asset
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found")


@app.put("/assets/{asset_id}", response_model=AssetResponse)
def update_asset(asset_id: int, asset_data: AssetUpdate):
    for asset in assets_db:
        if asset["id"] == asset_id:
            for other_asset in assets_db:
                if other_asset["id"] != asset_id and other_asset["serial_number"] == asset_data.serial_number:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Serial number '{asset_data.serial_number}' is already used by another asset."
                    )
            
            asset.update(asset_data.model_dump())
            return asset
            
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found")


@app.delete("/assets/{asset_id}", status_code=status.HTTP_200_OK)
def delete_asset(asset_id: int):
    for index, asset in enumerate(assets_db):
        if asset["id"] == asset_id:
            assets_db.pop(index)
            return {"success": True, "message": f"Asset with ID {asset_id} has been deleted."}
            
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found")


@app.post("/allocations", response_model=AllocationResponse, status_code=status.HTTP_201_CREATED)
def create_allocation(allocation_data: AllocationCreate):
    global allocation_id_counter
    
    target_asset = None
    for asset in assets_db:
        if asset["id"] == allocation_data.asset_id:
            target_asset = asset
            break
            
    if not target_asset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail=f"Asset with ID {allocation_data.asset_id} not found."
        )
        
    if target_asset["status"] != AssetStatus.READY:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Cannot allocate. Asset status is '{target_asset['status']}', but it must be 'READY'."
        )
        
    if allocation_data.allocated_quantity > target_asset["stock_available"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Requested quantity ({allocation_data.allocated_quantity}) exceeds available stock ({target_asset['stock_available']})."
        )
        
    target_asset["stock_available"] -= allocation_data.allocated_quantity
    
    if target_asset["stock_available"] == 0:
        target_asset["status"] = AssetStatus.ALLOCATED

    new_allocation = allocation_data.model_dump()
    new_allocation["id"] = allocation_id_counter
    new_allocation["start_date"] = new_allocation["start_date"].isoformat()
    
    allocations_db.append(new_allocation)
    allocation_id_counter += 1
    
    return new_allocation


@app.get("/allocations", response_model=List[AllocationResponse])
def get_allocations():
    return allocations_db