package com.example.neighbour;

import android.app.assist.AssistStructure;
import android.os.CancellationSignal;
import android.service.autofill.AutofillService;
import android.service.autofill.FillCallback;
import android.service.autofill.FillContext;
import android.service.autofill.FillRequest;
import android.service.autofill.SaveCallback;
import android.service.autofill.SaveRequest;
import android.util.Log;
import java.util.List;

/** Stands in for a password manager. It has no passwords, and only writes down for which app Android asks it. */
public class Passwords extends AutofillService {
    @Override
    public void onFillRequest(FillRequest request, CancellationSignal signal, FillCallback callback) {
        List<FillContext> asked = request.getFillContexts();
        AssistStructure screen = asked.get(asked.size() - 1).getStructure();
        Log.i("Passwords", screen.getActivityComponent().getPackageName());
        callback.onSuccess(null);
    }

    @Override
    public void onSaveRequest(SaveRequest request, SaveCallback callback) {
        callback.onSuccess();
    }
}
