package com.example.neighbour;

import android.app.Activity;
import android.os.Bundle;
import android.widget.TextView;

/** Another app on the device. It shows the address that it was given, letter by letter as it came. */
public class Neighbour extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        TextView address = new TextView(this);
        address.setPadding(50, 300, 50, 50);
        address.setText(getPackageName() + " got " + getIntent().getDataString());
        setContentView(address);
    }
}
